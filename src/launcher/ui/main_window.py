"""Ana pencere: arama/filtre, kart ızgarası, son kullanılanlar, log paneli ve durum çubuğu."""

from __future__ import annotations

import hashlib
import logging
import os
import unicodedata
from pathlib import Path

from PySide6.QtCore import QFileSystemWatcher, Qt, QTimer
from PySide6.QtGui import QCloseEvent, QIcon, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSplitter,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from .. import strings as T
from ..i18n import LANGUAGE_NAMES, LANGUAGES, get_language, set_language
from ..context import AppContext
from ..core.errors import LauncherError
from ..core.models import CATEGORIES, CATEGORY_ICONS, OS_LABELS, Status, category_label
from ..core.platform import mount_command, open_in_editor, open_path
from ..core.runner import SYSTEM_LOG_ID
from .bridge import RunnerBridge
from .card import AppCard
from .dialogs import PlanDialog, confirm_dangerous, show_error, show_messages
from .flow_layout import FlowLayout
from .log_panel import LogPanel
from .update import UpdateController, restart_app

log = logging.getLogger("launcher.ui")

_STATUS_HINTS = {  # strings modülündeki anahtarlar (aktif dilde çözülür)
    Status.MISSING: "HINT_MISSING",
    Status.UNMOUNTED: "HINT_UNMOUNTED",
    Status.NO_PROFILE: "HINT_NO_PROFILE",
    Status.ERROR: "HINT_ERROR",
}


def fold(text: str) -> str:
    """Türkçe/aksan duyarsız arama için metni sadeleştirir (ı/İ/ç/ş… → i/c/s…)."""
    text = text.replace("İ", "i").replace("I", "i").replace("ı", "i")
    text = unicodedata.normalize("NFKD", text)
    return "".join(c for c in text if not unicodedata.combining(c)).lower()


class MainWindow(QMainWindow):
    def __init__(self, root: Path, dry_run: bool = False, app_dir: Path | None = None):
        super().__init__()
        self.bridge = RunnerBridge()
        self.ctx = AppContext(root, self.bridge.callbacks(), app_dir=app_dir)
        self.cards: dict[str, AppCard] = {}
        self.dry_run = dry_run or self.ctx.settings.dry_run
        self.category_filter: str | None = None
        self.tag_filter: set[str] = set()
        self._config_hash = self._hash_config()
        self._open_boxes: list[QMessageBox] = []

        self.setWindowTitle(f"{T.WINDOW_TITLE} — {OS_LABELS[self.ctx.os_name]}")
        self.resize(1320, 860)
        self._build_ui()
        self._connect()
        self._populate()
        self._show_report(self.ctx.last_report, initial=True)

        self.refresh_timer = QTimer(self)
        self.refresh_timer.timeout.connect(self._refresh_statuses)
        self.refresh_timer.start(int(self.ctx.settings.status_refresh_seconds * 1000))

        self.updates = UpdateController(self, self.update_btn, self.ctx.app_dir, self.ctx.data_dir,
                                        auto_check=self.ctx.settings.check_updates)

        self.watcher = QFileSystemWatcher(self)
        self._watch_config()
        self.reload_debounce = QTimer(self)
        self.reload_debounce.setSingleShot(True)
        self.reload_debounce.setInterval(400)
        self.reload_debounce.timeout.connect(self._on_config_changed)
        self.watcher.fileChanged.connect(lambda _p: self.reload_debounce.start())
        self.watcher.directoryChanged.connect(lambda _p: self.reload_debounce.start())

        self._log_system(T.MSG_STARTED.format(o=OS_LABELS[self.ctx.os_name]))

    # ================================================================== #
    # Arayüz kurulumu
    # ================================================================== #
    def _build_ui(self) -> None:
        central = QWidget()
        outer = QVBoxLayout(central)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        # --- Üst çubuk ---
        header = QFrame()
        header.setObjectName("Header")
        h = QHBoxLayout(header)
        h.setContentsMargins(16, 10, 16, 10)
        h.setSpacing(8)
        logo = QLabel()
        logo_path = self.ctx.app_dir / "assets" / "icons" / "app.svg"
        if logo_path.exists():
            logo.setPixmap(QIcon(str(logo_path)).pixmap(34, 34))
        title_box = QVBoxLayout()
        title_box.setSpacing(0)
        title = QLabel(T.WINDOW_TITLE)
        title.setObjectName("AppTitle")
        self.subtitle = QLabel()
        self.subtitle.setObjectName("AppSubtitle")
        title_box.addWidget(title)
        title_box.addWidget(self.subtitle)
        self.os_badge = QLabel(f"{'🐧' if self.ctx.os_name == 'linux' else '🪟'} {OS_LABELS[self.ctx.os_name]}")
        self.os_badge.setObjectName("OsBadge")
        self.os_badge.setToolTip(T.OS_PROFILE_TIP)
        self.search = QLineEdit()
        self.search.setPlaceholderText(T.SEARCH_PLACEHOLDER)
        self.search.setClearButtonEnabled(True)
        self.search.setMinimumWidth(180)
        self.search.setMaximumWidth(420)
        search_icon = self.ctx.app_dir / "assets" / "icons" / "search.svg"
        if search_icon.exists():
            self.search.addAction(QIcon(str(search_icon)), QLineEdit.ActionPosition.LeadingPosition)
        self.fav_btn = QToolButton()
        self.fav_btn.setText(T.FAVORITES_ONLY)
        self.fav_btn.setCheckable(True)
        # Aktif OS için profili olmayan kartlar (ör. Linux'ta yalnızca-Windows programları)
        self.hidden_btn = QToolButton()
        self.hidden_btn.setCheckable(True)
        self.hidden_btn.setChecked(not self.ctx.settings.hide_unsupported)
        self.dry_cb = QCheckBox(T.DRY_RUN)
        self.dry_cb.setToolTip(T.DRY_RUN_TIP)
        self.dry_cb.setChecked(self.dry_run)
        self.reload_btn = QPushButton(T.RELOAD)
        self.reload_btn.setToolTip(T.RELOAD_TIP)
        # Yapılandırma menüsü: apps.json / settings.json / yapılandırma klasörü
        self.cfg_btn = QToolButton()
        self.cfg_btn.setText("⚙")
        self.cfg_btn.setToolTip(T.CONFIG_MENU_TIP)
        self.cfg_btn.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        cfg_menu = QMenu(self.cfg_btn)
        cfg_menu.addAction(T.OPEN_CONFIG_ACTION, lambda: self._open_config(None))
        cfg_menu.addAction(T.OPEN_SETTINGS_ACTION, self._open_settings)
        cfg_menu.addSeparator()
        cfg_menu.addAction(T.OPEN_CONFIG_DIR, lambda: self._safe_open(str(self.ctx.config.config_dir)))
        self.cfg_btn.setMenu(cfg_menu)
        self.log_toggle = QToolButton()
        self.log_toggle.setText(T.LOG_TOGGLE)
        self.log_toggle.setCheckable(True)
        self.log_toggle.setChecked(True)
        # Dil seçici: seçim settings.json'a yazılır ve launcher yeniden başlatılır
        self.lang_btn = QToolButton()
        self.lang_btn.setText(f"🌐 {get_language().upper()}")
        self.lang_btn.setToolTip(T.LANG_TIP)
        self.lang_btn.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        lang_menu = QMenu(self.lang_btn)
        for code in LANGUAGES:
            act = lang_menu.addAction(LANGUAGE_NAMES[code])
            act.setCheckable(True)
            act.setChecked(code == get_language())
            act.triggered.connect(lambda _c=False, c=code: self._change_language(c))
        self.lang_btn.setMenu(lang_menu)
        self.update_btn = QToolButton()
        h.addWidget(logo)
        h.addLayout(title_box)
        h.addSpacing(10)
        h.addWidget(self.os_badge)
        h.addStretch(1)
        h.addWidget(self.search)
        h.addWidget(self.fav_btn)
        h.addWidget(self.hidden_btn)
        h.addSpacing(8)
        h.addWidget(self.dry_cb)
        h.addWidget(self.reload_btn)
        h.addWidget(self.cfg_btn)
        h.addWidget(self.log_toggle)
        h.addWidget(self.lang_btn)
        h.addWidget(self.update_btn)
        outer.addWidget(header)

        # --- Dry-run ve hata şeritleri ---
        self.dry_banner = QLabel(T.DRY_RUN_BANNER)
        self.dry_banner.setObjectName("DryRunBanner")
        self.dry_banner.setVisible(self.dry_run)
        outer.addWidget(self.dry_banner)

        self.alert_bar = QFrame()
        self.alert_bar.setObjectName("AlertBar")
        ab = QHBoxLayout(self.alert_bar)
        ab.setContentsMargins(14, 6, 14, 6)
        self.alert_label = QLabel()
        self.alert_label.setWordWrap(True)
        self.alert_btn = QPushButton(T.ALERT_DETAILS)
        ab.addWidget(self.alert_label, 1)
        ab.addWidget(self.alert_btn)
        self.alert_bar.hide()
        outer.addWidget(self.alert_bar)

        # --- Gövde: kenar çubuğu + kartlar / log ---
        body = QSplitter(Qt.Orientation.Horizontal)
        body.setChildrenCollapsible(False)

        sidebar = QFrame()
        sidebar.setObjectName("Sidebar")
        sidebar.setMinimumWidth(190)
        sidebar.setMaximumWidth(260)
        sb = QVBoxLayout(sidebar)
        sb.setContentsMargins(10, 4, 10, 10)
        sb.setSpacing(2)
        lbl = QLabel(T.CATEGORIES_TITLE)
        lbl.setObjectName("SidebarTitle")
        sb.addWidget(lbl)
        self.cat_list = QListWidget()
        self.cat_list.setFixedHeight(7 * 34)
        sb.addWidget(self.cat_list)
        lbl2 = QLabel(T.TAGS_TITLE)
        lbl2.setObjectName("SidebarTitle")
        sb.addWidget(lbl2)
        self.tag_list = QListWidget()
        sb.addWidget(self.tag_list, 1)
        body.addWidget(sidebar)

        right = QSplitter(Qt.Orientation.Vertical)
        right.setChildrenCollapsible(False)
        content = QWidget()
        content.setObjectName("ContentArea")
        cl = QVBoxLayout(content)
        cl.setContentsMargins(22, 16, 12, 0)
        cl.setSpacing(12)

        section = QHBoxLayout()
        section.setSpacing(10)
        self.section_title = QLabel(T.ALL)
        self.section_title.setObjectName("SectionTitle")
        self.section_count = QLabel()
        self.section_count.setObjectName("SectionCount")
        section.addWidget(self.section_title)
        section.addWidget(self.section_count)
        section.addStretch(1)
        cl.addLayout(section)

        self.recent_band = QWidget()
        self.recent_band.setObjectName("RecentBand")
        self.recent_layout = QHBoxLayout(self.recent_band)
        self.recent_layout.setContentsMargins(0, 0, 0, 0)
        self.recent_layout.setSpacing(6)
        cl.addWidget(self.recent_band)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.card_area = QWidget()
        self.card_area.setObjectName("CardArea")
        self.flow = FlowLayout(self.card_area)
        self.flow.setContentsMargins(0, 4, 8, 16)
        self.scroll.setWidget(self.card_area)
        cl.addWidget(self.scroll, 1)
        self.empty_label = QLabel()
        self.empty_label.setObjectName("EmptyLabel")
        self.empty_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty_label.hide()
        cl.addWidget(self.empty_label)
        right.addWidget(content)

        self.log_panel = LogPanel(self.ctx.settings.log_max_lines)
        right.addWidget(self.log_panel)
        right.setStretchFactor(0, 4)
        right.setStretchFactor(1, 1)
        right.setSizes([680, 170])
        body.addWidget(right)
        body.setStretchFactor(1, 1)
        outer.addWidget(body, 1)
        self.setCentralWidget(central)

        # --- Durum çubuğu: sürücüler ---
        self.drive_labels: list[QLabel] = []

        QShortcut(QKeySequence("Ctrl+F"), self, activated=self.search.setFocus)
        QShortcut(QKeySequence("F5"), self, activated=self.reload_config)
        QShortcut(QKeySequence("Escape"), self, activated=self.search.clear)
        QShortcut(QKeySequence("Ctrl+L"), self, activated=self.log_toggle.toggle)

    def _connect(self) -> None:
        self.search.textChanged.connect(self._apply_filters)
        self.fav_btn.toggled.connect(self._apply_filters)
        self.hidden_btn.toggled.connect(lambda _: (self._rebuild_sidebar(), self._apply_filters()))
        self.dry_cb.toggled.connect(self._set_dry_run)
        self.reload_btn.clicked.connect(self.reload_config)
        self.log_toggle.toggled.connect(self.log_panel.setVisible)
        self.alert_btn.clicked.connect(self._show_report_details)
        self.cat_list.currentItemChanged.connect(self._on_category)
        self.tag_list.itemChanged.connect(self._on_tag)
        self.log_panel.open_log_file.connect(
            lambda: self._safe_open(str(self.ctx.data_dir / "launcher.log")))
        self.log_panel.open_log_dir.connect(lambda: self._safe_open(str(self.ctx.data_dir)))

        self.bridge.output.connect(self.log_panel.append)
        self.bridge.status.connect(self._on_status)
        self.bridge.error.connect(self._on_error)
        self.bridge.finished.connect(lambda *_: self._refresh_recent())
        self.bridge.utility_done.connect(self._on_utility_done)

    # ================================================================== #
    # Doldurma ve filtreleme
    # ================================================================== #
    def _populate(self) -> None:
        items = self.ctx.items
        ids = {i.id for i in items}
        for removed in set(self.cards) - ids:
            card = self.cards.pop(removed)
            card.setParent(None)
            card.deleteLater()
        for item in items:
            card = self.cards.get(item.id)
            if card is None:
                card = AppCard(item)
                card.setParent(self.card_area)
                card.start_requested.connect(self.request_start)
                card.stop_requested.connect(self.request_stop)
                card.mount_requested.connect(self.request_mount)
                card.log_requested.connect(self.show_log)
                card.config_requested.connect(self._open_config)
                card.favorite_toggled.connect(self.toggle_favorite)
                card.preview_requested.connect(lambda i: self.request_start(i, force_preview=True))
                card.open_folder_requested.connect(self.open_target_folder)
                self.cards[item.id] = card
            else:
                card.set_item(item)
            card.set_dry_run(self.dry_run)
            card.set_running(self.ctx.runner.is_running(item.id))
            card.set_stats(self.ctx.history.get(item.id))

        self._rebuild_sidebar()
        self.log_panel.set_items({i.id: i.name for i in items})
        self._rebuild_drive_labels()
        self._refresh_statuses()
        self._refresh_recent()
        self._apply_filters()

    def _supported(self, item) -> bool:
        return item.profile_for(self.ctx.os_name) is not None

    def _pool(self) -> list:
        """Gizleme ayarına göre listelenebilecek öğeler."""
        if self.hidden_btn.isChecked():
            return list(self.ctx.items)
        return [i for i in self.ctx.items if self._supported(i)]

    def _rebuild_sidebar(self) -> None:
        pool = self._pool()
        counts = {c: 0 for c in CATEGORIES}
        for item in pool:
            counts[item.category] = counts.get(item.category, 0) + 1
        self.cat_list.blockSignals(True)
        self.cat_list.clear()
        all_item = QListWidgetItem(f"✦  {T.ALL}  ({len(pool)})")
        all_item.setData(Qt.ItemDataRole.UserRole, None)
        self.cat_list.addItem(all_item)
        selected = all_item
        for cat in CATEGORIES:
            li = QListWidgetItem(f"{CATEGORY_ICONS[cat]}  {category_label(cat)}  ({counts[cat]})")
            li.setData(Qt.ItemDataRole.UserRole, cat)
            self.cat_list.addItem(li)
            if cat == self.category_filter:
                selected = li
        self.cat_list.setCurrentItem(selected)
        self.cat_list.blockSignals(False)

        tags = sorted({t for i in pool for t in i.tags}, key=fold)
        self.tag_filter &= set(tags)
        self.tag_list.blockSignals(True)
        self.tag_list.clear()
        for tag in tags:
            n = sum(1 for i in pool if tag in i.tags)
            li = QListWidgetItem(f"#{tag}  ({n})")
            li.setData(Qt.ItemDataRole.UserRole, tag)
            li.setFlags(li.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            li.setCheckState(Qt.CheckState.Checked if tag in self.tag_filter else Qt.CheckState.Unchecked)
            self.tag_list.addItem(li)
        self.tag_list.blockSignals(False)

    def _on_category(self, current: QListWidgetItem | None, _prev=None) -> None:
        self.category_filter = current.data(Qt.ItemDataRole.UserRole) if current else None
        self._apply_filters()

    def _on_tag(self, li: QListWidgetItem) -> None:
        tag = li.data(Qt.ItemDataRole.UserRole)
        if li.checkState() == Qt.CheckState.Checked:
            self.tag_filter.add(tag)
        else:
            self.tag_filter.discard(tag)
        self._apply_filters()

    def _matches(self, item, words: list[str]) -> bool:
        if not self.hidden_btn.isChecked() and not self._supported(item):
            return False
        if self.fav_btn.isChecked() and not item.favorite:
            return False
        if self.category_filter and item.category != self.category_filter:
            return False
        if self.tag_filter and not self.tag_filter.intersection(item.tags):
            return False
        if words:
            hay = fold(" ".join([item.name, item.description, item.category, item.id, *item.tags]))
            return all(w in hay for w in words)
        return True

    def _apply_filters(self) -> None:
        words = fold(self.search.text()).split()
        ordered = sorted(self.ctx.items, key=lambda i: (not i.favorite, fold(i.name)))
        self.flow.clear_items()
        visible = 0
        for item in ordered:
            card = self.cards[item.id]
            show = self._matches(item, words)
            card.setVisible(show)
            if show:
                self.flow.addWidget(card)
                visible += 1
        self.flow.invalidate()
        self.card_area.updateGeometry()
        if self.fav_btn.isChecked():
            title = T.FAVORITES_TITLE
        elif self.category_filter:
            title = f"{CATEGORY_ICONS[self.category_filter]}  {category_label(self.category_filter)}"
        else:
            title = T.ALL
        if self.tag_filter:
            title += "  ·  " + ", ".join(f"#{t}" for t in sorted(self.tag_filter, key=fold))
        self.section_title.setText(title)
        self.section_count.setText(T.ITEMS_COUNT.format(n=visible) + (f"  ·  “{self.search.text()}”" if words else ""))
        self._update_subtitle()
        n_hidden = sum(1 for i in self.ctx.items if not self._supported(i))
        self.hidden_btn.setVisible(n_hidden > 0)
        self.hidden_btn.setText((T.HIDDEN_BTN_SHOWN if self.hidden_btn.isChecked() else T.HIDDEN_BTN).format(n=n_hidden))
        self.hidden_btn.setToolTip(T.HIDDEN_TIP.format(n=n_hidden))
        if not self.ctx.items:
            self.empty_label.setText(T.NO_ITEMS)
        else:
            self.empty_label.setText(T.NO_RESULTS)
        self.empty_label.setVisible(visible == 0)
        self.scroll.setVisible(visible > 0)

    def _update_subtitle(self) -> None:
        self.subtitle.setText(T.SUBTITLE.format(
            n=len(self.ctx.items),
            f=sum(1 for i in self.ctx.items if i.favorite),
            r=len(self.ctx.runner.running_ids()),
        ))

    def _refresh_recent(self) -> None:
        while self.recent_layout.count():
            w = self.recent_layout.takeAt(0).widget()
            if w:
                w.deleteLater()
        ids = [i for i in self.ctx.history.recent(self.ctx.settings.recent_limit) if i in self.ctx.items_by_id]
        self.recent_band.setVisible(bool(ids))
        if not ids:
            return
        lbl = QLabel(T.RECENT)
        lbl.setObjectName("RecentLabel")
        self.recent_layout.addWidget(lbl)
        for item_id in ids:
            item = self.ctx.items_by_id[item_id]
            btn = QPushButton(f"{item.icon or CATEGORY_ICONS.get(item.category, '')} {item.name}")
            btn.setObjectName("RecentChip")
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            stats = self.ctx.history.get(item_id)
            btn.setToolTip(T.RECENT_TIP.format(n=stats.count))
            btn.clicked.connect(lambda _=False, i=item_id: self.request_start(i))
            self.recent_layout.addWidget(btn)
        self.recent_layout.addStretch(1)
        for item_id, card in self.cards.items():
            card.set_stats(self.ctx.history.get(item_id))

    # ================================================================== #
    # Durumlar ve sürücüler
    # ================================================================== #
    def _refresh_statuses(self) -> None:
        for item in self.ctx.items:
            card = self.cards.get(item.id)
            if card and not self.ctx.runner.is_running(item.id):
                card.set_check(self.ctx.check(item))
        self._update_drive_labels()

    def _rebuild_drive_labels(self) -> None:
        for lbl in self.drive_labels:
            self.statusBar().removeWidget(lbl)
            lbl.deleteLater()
        self.drive_labels = []
        for _ in self.ctx.settings.drives:
            lbl = QLabel()
            self.statusBar().addPermanentWidget(lbl)
            self.drive_labels.append(lbl)
        self._update_drive_labels()

    def _update_drive_labels(self) -> None:
        for lbl, ds in zip(self.drive_labels, self.ctx.drive_statuses()):
            if not ds.mounted:
                lbl.setObjectName("DriveBad")
                lbl.setText(T.DRIVE_NOT_MOUNTED.format(d=ds.spec.display))
            elif ds.read_only:
                lbl.setObjectName("DriveWarn")
                lbl.setText(T.DRIVE_READ_ONLY.format(d=ds.spec.display))
            else:
                lbl.setObjectName("DriveOk")
                lbl.setText(f"● {ds.spec.display}")
            lbl.setToolTip(ds.message)
            lbl.style().unpolish(lbl)
            lbl.style().polish(lbl)

    # ================================================================== #
    # Aksiyonlar
    # ================================================================== #
    def request_start(self, item_id: str, force_preview: bool = False) -> None:
        item = self.ctx.items_by_id.get(item_id)
        if item is None:
            return
        if self.ctx.runner.is_running(item_id):
            self.statusBar().showMessage(T.MSG_ALREADY_RUNNING.format(n=item.name), 4000)
            return
        check = self.ctx.check(item)
        try:
            plan = self.ctx.plan(item)
        except LauncherError as err:
            show_error(self, item.name, err)
            return

        if self.dry_run or force_preview:
            note = "" if check.ok else T.DLG_NOT_STARTABLE_NOTE.format(s=check.status.label, m=check.message)
            dlg = PlanDialog(self, plan, allow_run=not self.dry_run and check.ok, note=note)
            self.log_panel.append(item_id, "info", T.MSG_PREVIEW_SHOWN)
            if dlg.exec() != QDialog.DialogCode.Accepted:
                return
        elif not check.ok:
            box = show_error(self, item.name, LauncherError(
                T.DLG_CANNOT_START.format(name=item.name),
                T.DLG_STATUS_LINE.format(s=check.status.label, m=check.message),
                getattr(T, _STATUS_HINTS[check.status]) if check.status in _STATUS_HINTS else "",
                code=check.status.value,
            ))
            self._maybe_show_log(box, item_id)
            return

        if plan.findings and self.ctx.settings.confirm_dangerous and not confirm_dangerous(self, plan):
            self.log_panel.append(item_id, "info", T.MSG_DANGER_DECLINED)
            return
        for w in plan.warnings:
            self.log_panel.append(item_id, "error", f"⚠ {w}")
        try:
            self.ctx.runner.launch(plan)
        except LauncherError as err:
            show_error(self, item.name, err)
            return
        self.cards[item_id].set_running(False, starting=True)

    def request_stop(self, item_id: str) -> None:
        if self.ctx.runner.stop(item_id):
            self.statusBar().showMessage(T.MSG_STOPPING.format(n=self.ctx.items_by_id[item_id].name), 4000)

    def request_mount(self, item_id: str) -> None:
        item = self.ctx.items_by_id.get(item_id)
        if item is None:
            return
        check = self.ctx.check(item)
        spec = check.unmounted_drive
        argv = mount_command(spec, self.ctx.os_name) if spec else None
        if spec is None or argv is None:
            QMessageBox.information(self, T.DLG_MOUNT_TITLE,
                                    T.DLG_MOUNT_MANUAL)
            return
        answer = QMessageBox.question(
            self, T.DLG_MOUNT_TITLE,
            T.DLG_MOUNT_TEXT.format(drive=spec.display, cmd=" ".join(argv)),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.Yes,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        self.log_panel.show_item(SYSTEM_LOG_ID)
        self.ctx.runner.run_utility(f"mount:{spec.name}", argv)

    def _on_utility_done(self, key: str, rc: int, text: str) -> None:
        if not key.startswith("mount:"):
            return
        name = key.split(":", 1)[1]
        spec = self.ctx.settings.drives.get(name)
        label = spec.display if spec else name
        if rc == 0:
            self.statusBar().showMessage(T.MSG_MOUNTED.format(d=label), 6000)
        else:
            show_error(self, label, LauncherError(
                T.DLG_MOUNT_FAILED,
                text or f"udisksctl exit code {rc}",
                T.DLG_MOUNT_FAILED_HINT,
                code="mount_failed",
            ))
        self._refresh_statuses()

    def show_log(self, item_id: str) -> None:
        self.log_toggle.setChecked(True)
        self.log_panel.show_item(item_id)

    def toggle_favorite(self, item_id: str, value: bool) -> None:
        item = self.ctx.items_by_id.get(item_id)
        if item is None:
            return
        try:
            self.ctx.config.set_favorite(item_id, value)
        except LauncherError as err:
            self.cards[item_id].star.setChecked(item.favorite)
            self.statusBar().showMessage(T.STATUS_FAVORITE_ERROR.format(err=err), 8000)
            return
        item.favorite = value
        self.cards[item_id].set_item(item)
        self._config_hash = self._hash_config()  # kendi yazdığımız değişiklik için yeniden yükleme yapma
        self._apply_filters()

    def open_target_folder(self, item_id: str) -> None:
        item = self.ctx.items_by_id.get(item_id)
        if item is None:
            return
        folder = None
        try:
            plan = self.ctx.plan(item)
            if plan.cwd and os.path.isdir(plan.cwd):
                folder = plan.cwd
            elif plan.main and plan.main.argv:
                for part in plan.main.argv:
                    if os.path.isabs(part) and os.path.exists(part):
                        folder = part if os.path.isdir(part) else os.path.dirname(part)
                        break
        except LauncherError:
            pass
        if folder:
            self._safe_open(folder)
        else:
            self.statusBar().showMessage(T.MSG_NO_FOLDER, 5000)

    def _open_config(self, item_id: str | None) -> None:
        line = self.ctx.config.find_item_line(item_id) if item_id else 1
        try:
            how = open_in_editor(self.ctx.config.apps_path, line, self.ctx.settings.editor, self.ctx.os_name)
            self._log_system(T.MSG_CONFIG_OPENED.format(h=how, l=line))
        except OSError as exc:
            show_error(self, "apps.json", LauncherError(T.DLG_EDITOR_FAIL, str(exc), T.DLG_EDITOR_HINT))

    def _open_settings(self) -> None:
        try:
            open_in_editor(self.ctx.config.settings_path, 1, self.ctx.settings.editor, self.ctx.os_name)
        except OSError as exc:
            show_error(self, "settings.json", LauncherError(T.DLG_EDITOR_FAIL, str(exc)))

    def _safe_open(self, path: str) -> None:
        try:
            open_path(path, self.ctx.os_name)
        except OSError as exc:
            self.statusBar().showMessage(T.MSG_OPEN_FAILED.format(p=path, e=exc), 6000)

    def _change_language(self, code: str) -> None:
        if code == get_language():
            return
        try:
            self.ctx.config.set_setting("language", code)
        except LauncherError as err:
            show_error(self, "settings.json", err)
            return
        self._config_hash = self._hash_config()
        set_language(code)  # yeniden başlatma onayı penceresi de yeni dilde çıksın
        self.statusBar().showMessage(T.LANG_RESTART, 3000)
        restart_app(self)  # çalışan uygulama varsa kullanıcı iptal edebilir

    def _set_dry_run(self, on: bool) -> None:
        self.dry_run = on
        self.dry_banner.setVisible(on)
        for card in self.cards.values():
            card.set_dry_run(on)
        self._log_system(T.MSG_DRY_ON if on else T.MSG_DRY_OFF)

    # ================================================================== #
    # Süreç motoru sinyalleri
    # ================================================================== #
    def _on_status(self, item_id: str, status_value: str, message: str) -> None:
        card = self.cards.get(item_id)
        if card is None:
            return
        status = Status(status_value)
        if status == Status.STARTING:
            card.set_running(False, starting=True)
        elif status == Status.RUNNING:
            card.set_running(True)
        else:
            card.set_running(False)
            card.set_runtime_error(message if status == Status.ERROR else None)
            item = self.ctx.items_by_id.get(item_id)
            if item:
                card.set_check(self.ctx.check(item))
            card.set_stats(self.ctx.history.get(item_id))
            self._refresh_recent()
        name = self.ctx.items_by_id[item_id].name if item_id in self.ctx.items_by_id else item_id
        if message:
            self.statusBar().showMessage(T.STATUS_LINE.format(n=name, s=status.label, m=message), 6000)
        self._update_subtitle()

    def _on_error(self, item_id: str, err: LauncherError) -> None:
        name = self.ctx.items_by_id[item_id].name if item_id in self.ctx.items_by_id else item_id
        box = show_error(self, name, err, modal=False)
        self._maybe_show_log(box, item_id)

    def _maybe_show_log(self, box: QMessageBox, item_id: str) -> None:
        log_btn = box.property("log_button")

        def clicked(btn) -> None:
            if btn is log_btn:
                self.show_log(item_id)

        if box.isVisible():  # modal olmayan pencere
            box.buttonClicked.connect(clicked)
            self._open_boxes.append(box)
            box.finished.connect(lambda *_: self._open_boxes.remove(box) if box in self._open_boxes else None)
        else:
            clicked(box.clickedButton())

    # ================================================================== #
    # Yapılandırma yeniden yükleme
    # ================================================================== #
    def _hash_config(self) -> bytes:
        h = hashlib.sha256()
        for p in (self.ctx.config.apps_path, self.ctx.config.settings_path):
            try:
                h.update(p.read_bytes())
            except OSError:
                h.update(b"-")
        return h.digest()

    def _watch_config(self) -> None:
        paths = [str(self.ctx.config.apps_path), str(self.ctx.config.settings_path), str(self.ctx.config.config_dir)]
        missing = [p for p in paths if os.path.exists(p) and p not in self.watcher.files() + self.watcher.directories()]
        if missing:
            self.watcher.addPaths(missing)

    def _on_config_changed(self) -> None:
        self._watch_config()  # atomik kaydetmede dosya izlemeden düşebilir
        new_hash = self._hash_config()
        if new_hash == self._config_hash:
            return
        self._log_system(T.MSG_CONFIG_CHANGED)
        self.reload_config()

    def reload_config(self) -> None:
        report = self.ctx.reload()
        self._config_hash = self._hash_config()
        self.refresh_timer.setInterval(int(self.ctx.settings.status_refresh_seconds * 1000))
        self.hidden_btn.blockSignals(True)
        self.hidden_btn.setChecked(not self.ctx.settings.hide_unsupported)
        self.hidden_btn.blockSignals(False)
        self._populate()
        self._show_report(report)
        self.statusBar().showMessage(T.STATUS_CONFIG_RELOADED.format(n=len(self.ctx.items)), 4000)

    def _show_report(self, report, initial: bool = False) -> None:
        errors, warnings = report.errors, report.warnings
        for e in errors:
            self.log_panel.append(SYSTEM_LOG_ID, "error", e)
        for w in warnings:
            self.log_panel.append(SYSTEM_LOG_ID, "info", f"⚠ {w}")
        if errors or report.apps.read_only:
            src = (errors[0] if errors else warnings[0]).splitlines()
            first = " ".join(line.strip() for line in src[:2])
            if len(first) > 220:
                first = first[:217] + "…"
            more = T.ALERT_MORE.format(n=len(errors) + len(warnings) - 1) if len(errors) + len(warnings) > 1 else ""
            self.alert_label.setText(f"⚠ {first}{more}")
            self.alert_bar.show()
        elif warnings:
            self.alert_label.setText(f"ℹ {warnings[0].splitlines()[0]}")
            self.alert_bar.show()
        else:
            self.alert_bar.hide()

    def _show_report_details(self) -> None:
        r = self.ctx.last_report
        show_messages(self, T.DLG_CONFIG_PROBLEMS, r.errors, r.warnings)

    def _log_system(self, text: str) -> None:
        self.log_panel.append(SYSTEM_LOG_ID, "info", text)
        log.info(text)

    # ================================================================== #
    # Kapanış
    # ================================================================== #
    def closeEvent(self, event: QCloseEvent) -> None:  # noqa: N802
        running = self.ctx.runner.running_ids()
        if not running:
            event.accept()
            return
        names = "\n".join(f"  • {self.ctx.items_by_id[i].name}" for i in running if i in self.ctx.items_by_id)
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Question)
        box.setWindowTitle(T.DLG_QUIT_TITLE)
        box.setText(T.DLG_QUIT_TEXT.format(n=len(running), names=names))
        box.setInformativeText(T.DLG_QUIT_INFO)
        stop = box.addButton(T.DLG_QUIT_STOP, QMessageBox.ButtonRole.DestructiveRole)
        leave = box.addButton(T.DLG_QUIT_LEAVE, QMessageBox.ButtonRole.AcceptRole)
        cancel = box.addButton(T.DLG_CANCEL, QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(cancel)
        box.exec()
        clicked = box.clickedButton()
        if clicked is stop:
            self.ctx.runner.stop_all(wait=True)
            event.accept()
        elif clicked is leave:
            event.accept()
        else:
            event.ignore()
