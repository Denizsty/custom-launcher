"""Ana pencere: arama/filtre, kart ızgarası, son kullanılanlar, log paneli ve durum çubuğu."""

from __future__ import annotations

import hashlib
import shutil
import threading
import time
import logging
import os
import unicodedata
from pathlib import Path

from PySide6.QtCore import QEasingCurve, QEvent, QFileSystemWatcher, QObject, QPropertyAnimation, Qt, QTimer, Signal
from PySide6.QtGui import QActionGroup, QCloseEvent, QIcon, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QDialog,
    QFileDialog,
    QFrame,
    QGraphicsOpacityEffect,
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
    QSystemTrayIcon,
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
from ..core.deepscan import full_scan
from ..core.games import scan_games
from ..core.scanner import scan_installed
from .editor import ItemEditorDialog
from .log_panel import LogPanel
from ..core.bootswitch import (
    explain_windows_result,
    find_windows_entry,
    linux_reboot_command,
    windows_reboot_command,
    windows_reboot_script,
)
from .extras import ExtrasMixin
from .extras2 import V16Mixin
from .groups import GroupDialog
from .wizard import SetupWizard
from ..core import backup, system
from ..core.monitor import UsageSampler, check_health
from ..core.textutil import fuzzy_score
from .quick import QuickLauncher
from .backup_dialog import BackupDialog
from .settings_dialog import SettingsDialog
from .stats import StatsDialog
from .theme import apply_theme
from .scan_dialog import ScanDialog
from .update import UpdateController, restart_app

log = logging.getLogger("launcher.ui")


class _UiSignals(QObject):
    health = Signal(str, bool, str)   # öğe, sağlıklı mı, açıklama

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


class MainWindow(V16Mixin, ExtrasMixin, QMainWindow):
    def __init__(self, root: Path, dry_run: bool = False, app_dir: Path | None = None):
        super().__init__()
        self.bridge = RunnerBridge()
        self.ctx = AppContext(root, self.bridge.callbacks(), app_dir=app_dir)
        AppCard.os_name = self.ctx.os_name
        AppCard.resolve_target = self._resolve_target
        self._selected: set[str] = set()
        self._focus_id: str | None = None
        self._visible_order: list[str] = []
        self._cols = 1
        self._scores: dict[str, int] = {}
        self._group_queue: list[str] = []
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

        # Canlı kaynak kullanımı ve sunucu sağlık kontrolleri
        self._sampler = UsageSampler()
        self._health: dict[str, dict] = {}
        self._restarts: dict[str, int] = {}
        self._pending_restart: set[str] = set()
        self._ui_signals = _UiSignals()
        self._ui_signals.health.connect(self._on_health_result)
        self.monitor_timer = QTimer(self)
        self.monitor_timer.timeout.connect(self._monitor_tick)
        self.monitor_timer.start(2000)
        QTimer.singleShot(1500, self._autostart)
        self._setup_extras()
        self._setup_v16()
        self._refresh_saved_filters()
        self.log_panel.command_entered.connect(self.send_console)
        self.log_panel.filter_changed.connect(self._update_console)
        if not self.ctx.settings.setup_done:
            QTimer.singleShot(1800, self.open_setup_wizard)

        self._quitting = False
        self._relayout_timer = QTimer(self)
        self._relayout_timer.setSingleShot(True)
        self._relayout_timer.setInterval(60)
        self._relayout_timer.timeout.connect(self._apply_filters)
        self.quick = QuickLauncher(self)
        self.quick.launch.connect(self.activate_item)
        self.quick.launch_group.connect(self.launch_group)
        self.tray: QSystemTrayIcon | None = None
        self._setup_tray()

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
        # Ekle menüsü: elle, kurulu programlardan, oyun kütüphanelerinden, grup
        self.add_btn = QToolButton()
        self.add_btn.setText("＋")
        self.add_btn.setObjectName("AddButton")
        self.add_btn.setToolTip(T.ADD_TIP)
        self.add_btn.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        add_menu = QMenu(self.add_btn)
        add_menu.addAction(T.ADD_NEW, self.new_item)
        add_menu.addAction(T.ADD_SCAN_ALL, lambda: self.scan_items("all"))
        add_menu.addSeparator()
        add_menu.addAction(T.ADD_SCAN_PROGRAMS, lambda: self.scan_items("programs"))
        add_menu.addAction(T.ADD_SCAN_GAMES, lambda: self.scan_items("games"))
        add_menu.addSeparator()
        add_menu.addAction(T.ADD_GROUP, lambda: self.edit_group(None))
        self.add_btn.setMenu(add_menu)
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
        # Görünüm menüsü: ızgara/kompakt/liste, sıralama, tema (anında uygulanır, settings.json'a kaydedilir)
        self.view_btn = QToolButton()
        self.view_btn.setText("▦")
        self.view_btn.setToolTip(T.VIEW_TIP)
        self.view_btn.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.view_menu = QMenu(self.view_btn)
        self.view_menu.aboutToShow.connect(self._fill_view_menu)
        self.view_btn.setMenu(self.view_menu)

        # Yapılandırma menüsü: apps.json / settings.json / yapılandırma klasörü
        self.cfg_btn = QToolButton()
        self.cfg_btn.setText("⚙")
        self.cfg_btn.setToolTip(T.CONFIG_MENU_TIP)
        self.cfg_btn.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        cfg_menu = QMenu(self.cfg_btn)
        cfg_menu.addAction(T.SET_MENU, self.open_settings_dialog)
        cfg_menu.addAction(T.WIZ_MENU, self.open_setup_wizard)
        cfg_menu.addSeparator()
        cfg_menu.addAction(T.OPEN_CONFIG_ACTION, lambda: self._open_config(None))
        cfg_menu.addAction(T.OPEN_SETTINGS_ACTION, self._open_settings)
        cfg_menu.addSeparator()
        cfg_menu.addAction(T.OPEN_CONFIG_DIR, lambda: self._safe_open(str(self.ctx.config.config_dir)))
        cfg_menu.addSeparator()
        cfg_menu.addAction(T.ST_MENU, self.show_stats)
        cfg_menu.addSeparator()
        cfg_menu.addAction(T.BK_MENU, self.show_backups)
        cfg_menu.addAction(T.BK_EXPORT, self.export_config)
        cfg_menu.addAction(T.BK_IMPORT, self.import_config)
        cfg_menu.addAction(T.BK_MOVE, self.move_config_location)
        cfg_menu.addSeparator()
        cfg_menu.addAction(T.FS_MENU, self.disable_fast_startup)
        cfg_menu.addAction(T.CLOCK_MENU, self.fix_clock)
        cfg_menu.addAction(T.HELP_MENU, self.show_help)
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
        other = "windows" if self.ctx.os_name == "linux" else "linux"
        self.power_btn = QToolButton()
        self.power_btn.setText("⏻")
        self.power_btn.setObjectName("PowerButton")
        self.power_btn.setToolTip(T.BOOT_TIP.format(o=OS_LABELS[other]))
        self.power_btn.clicked.connect(self.reboot_to_other_os)
        h.addWidget(logo)
        h.addLayout(title_box)
        h.addSpacing(10)
        h.addWidget(self.os_badge)
        h.addStretch(1)
        h.addWidget(self.search)
        h.addWidget(self.add_btn)
        h.addWidget(self.fav_btn)
        h.addWidget(self.hidden_btn)
        h.addSpacing(8)
        h.addWidget(self.dry_cb)
        h.addWidget(self.reload_btn)
        h.addWidget(self.view_btn)
        h.addWidget(self.cfg_btn)
        h.addWidget(self.log_toggle)
        h.addWidget(self.lang_btn)
        h.addWidget(self.update_btn)
        h.addWidget(self.power_btn)
        self.bell_btn = self._build_bell()
        h.insertWidget(h.indexOf(self.lang_btn), self.bell_btn)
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
        # Kayıtlı filtreler (#7)
        frow = QHBoxLayout()
        self.filter_title = QLabel(T.FILTERS_TITLE)
        self.filter_title.setObjectName("SidebarTitle")
        save_filter = QToolButton()
        save_filter.setText("＋")
        save_filter.setToolTip(T.FILTER_SAVE)
        save_filter.setObjectName("Ghost")
        save_filter.clicked.connect(self.save_current_filter)
        frow.addWidget(self.filter_title)
        frow.addStretch(1)
        frow.addWidget(save_filter)
        sb.addLayout(frow)
        self.filter_list = QListWidget()
        self.filter_list.itemClicked.connect(self.apply_saved_filter)
        self.filter_list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.filter_list.customContextMenuRequested.connect(self._saved_filter_menu)
        self.filter_list.hide()
        sb.addWidget(self.filter_list)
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

        self.group_band = QWidget()
        self.group_band.setObjectName("RecentBand")
        self.group_layout = QHBoxLayout(self.group_band)
        self.group_layout.setContentsMargins(0, 0, 0, 0)
        self.group_layout.setSpacing(6)
        cl.addWidget(self.group_band)

        self.selection_bar = self._build_selection_bar()
        cl.addWidget(self.selection_bar)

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
        QShortcut(QKeySequence("Ctrl+K"), self, activated=self.open_quick)
        QShortcut(QKeySequence("Ctrl+N"), self, activated=self.new_item)
        QShortcut(QKeySequence("Ctrl+Z"), self, activated=self.undo_last)
        QShortcut(QKeySequence("Ctrl+,"), self, activated=self.open_settings_dialog)
        QShortcut(QKeySequence("F1"), self, activated=self.show_help)
        # Ok tuşları kaydırma alanına ve aramaya gitmeden önce kart gezintisine yönlendirilir
        self.scroll.installEventFilter(self)
        self.search.installEventFilter(self)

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
        self.bridge.finished.connect(self._on_finished_extras)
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
                card.edit_requested.connect(self.edit_item)
                card.duplicate_requested.connect(self.duplicate_item)
                card.delete_requested.connect(self.delete_item)
                card.drop_requested.connect(self.move_item)
                card.select_toggled.connect(self.toggle_select)
                card.activated.connect(self.activate_item)
                card.focus_requested.connect(self.focus_item_window)
                card.cover_requested.connect(self.fetch_cover)
                card.saves_backup_requested.connect(self.backup_item_saves)
                card.saves_restore_requested.connect(self.restore_item_saves)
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
        self._refresh_groups()
        self._apply_filters()
        if hasattr(self, "_v16"):
            self._refresh_saved_filters()
            QTimer.singleShot(500, self._load_protondb)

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
            score = fuzzy_score(self.search.text(), item.name,
                                " ".join([item.description, item.category, category_label(item.category), item.id, *item.tags]))
            self._scores[item.id] = score or 0
            return score is not None
        return True

    def _apply_filters(self) -> None:
        words = fold(self.search.text()).split()
        sort = self.ctx.settings.sort
        if sort == "manual":
            ordered = list(self.ctx.items)  # apps.json sırası (sürükle-bırakla değişir)
        elif sort == "name":
            ordered = sorted(self.ctx.items, key=lambda i: fold(i.name))
        elif sort == "usage":
            ordered = sorted(self.ctx.items, key=lambda i: (-self.ctx.history.get(i.id).count, fold(i.name)))
        else:
            ordered = sorted(self.ctx.items, key=lambda i: (not i.favorite, fold(i.name)))
        AppCard.drag_enabled = sort == "manual" and not words
        view = self.ctx.settings.view
        avail = max(self.scroll.viewport().width() - 10, 300)
        list_width = max(avail - 4, 600)
        # Duyarlı genişlik: sütun sayısını sığdır, kalan boşluğu kartlara paylaştır (#1)
        spacing = 14
        scale = max(0.7, min(self.ctx.settings.card_scale, 1.6))
        min_w, max_w = (int(220 * scale), int(300 * scale)) if view == "compact" else (int(300 * scale), int(400 * scale))
        self._cols = 1 if view == "list" else max(1, (avail + spacing) // (min_w + spacing))
        card_width = min(max_w, (avail - (self._cols - 1) * spacing) // self._cols)
        self._scores: dict[str, int] = {}
        shown = [item for item in ordered if self._matches(item, words)]
        if words:  # aramada en iyi eşleşme önde (bulanık arama, #8)
            shown.sort(key=lambda i: -self._scores.get(i.id, 0))
        shown_ids = {i.id for i in shown}
        self.flow.clear_items()
        for item in ordered:
            if item.id not in shown_ids:
                self.cards[item.id].setVisible(False)
        for item in shown:
            card = self.cards[item.id]
            card.setVisible(True)
            card.set_view(view, list_width, card_width)
            card.set_selected(item.id in self._selected)
            self.flow.addWidget(card)
        visible = len(shown)
        self._visible_order = [i.id for i in shown]
        if self._focus_id not in shown_ids:
            self._focus_id = None
        self._update_selection_bar()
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
        self.section_count.setText(T.ITEMS_COUNT.format(n=visible) + (f'  ·  "{self.search.text()}"' if words else ""))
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

    def _on_finished_extras(self, item_id: str, _rc, _runtime: float) -> None:
        item = self.ctx.items_by_id.get(item_id)
        if item and item.saves and item.backup_saves_on_exit:
            self.backup_item_saves(item_id, quiet=True)

    def _resolve_target(self, item) -> str | None:
        """Kart ikonları için öğenin aktif OS'teki hedef dosya yolu (çözülemezse None)."""
        profile = item.profile_for(self.ctx.os_name)
        if profile is None or profile.type not in ("executable", "script"):
            return None
        try:
            target = self.ctx.resolver.expand_path(profile.target)
        except LauncherError:
            return None
        return target if os.path.isabs(target) else shutil.which(profile.target)

    # ================================================================== #
    # Gruplar (modlar)
    # ================================================================== #
    def _refresh_groups(self) -> None:
        while self.group_layout.count():
            w = self.group_layout.takeAt(0).widget()
            if w:
                w.deleteLater()
        groups = self.ctx.groups
        self.group_band.setVisible(bool(groups))
        if not groups:
            return
        lbl = QLabel(T.GRP_BAND)
        lbl.setObjectName("RecentLabel")
        self.group_layout.addWidget(lbl)
        running = set(self.ctx.runner.running_ids())
        for group in groups:
            active = any(i in running for i in group.items)
            btn = QToolButton()
            btn.setObjectName("GroupChip")
            btn.setProperty("active", "true" if active else "false")
            btn.setText(f"{'■' if active else '▶'}  {group.icon + ' ' if group.icon else ''}{group.name}")
            btn.setToolTip(T.GRP_TIP.format(n=len(group.items), names=", ".join(
                self.ctx.items_by_id[i].name for i in group.items if i in self.ctx.items_by_id)))
            btn.setPopupMode(QToolButton.ToolButtonPopupMode.MenuButtonPopup)
            menu = QMenu(btn)
            menu.addAction(T.GRP_START, lambda _=False, g=group.id: self.launch_group(g))
            menu.addAction(T.GRP_STOP, lambda _=False, g=group.id: self.stop_group(g))
            menu.addSeparator()
            menu.addAction(T.MENU_EDIT, lambda _=False, g=group.id: self.edit_group(g))
            menu.addAction(T.MENU_DELETE, lambda _=False, g=group.id: self._config_write(
                lambda: self.ctx.config.delete_group(g)))
            btn.setMenu(menu)
            btn.clicked.connect(lambda _=False, g=group.id, a=active: self.stop_group(g) if a else self.launch_group(g))
            self.group_layout.addWidget(btn)
        self.group_layout.addStretch(1)

    def edit_group(self, group_id: str | None) -> None:
        raw = self.ctx.config.raw_group(group_id) if group_id else None
        dlg = GroupDialog(self, raw, self.ctx.items)
        if dlg.exec() == QDialog.DialogCode.Accepted and dlg.result_raw:
            self._config_write(lambda: self.ctx.config.save_group(dlg.result_raw, group_id))

    def launch_group(self, group_id: str) -> None:
        group = next((g for g in self.ctx.groups if g.id == group_id), None)
        if group is None:
            return
        self._log_system(T.GRP_STARTING.format(g=group.name, n=len(group.items)))
        queue = [i for i in group.items if not self.ctx.runner.is_running(i)]

        def step() -> None:
            if not queue:
                self._refresh_groups()
                return
            item_id = queue.pop(0)
            self.request_start(item_id)
            QTimer.singleShot(int(group.delay * 1000), step)

        step()

    def stop_group(self, group_id: str) -> None:
        group = next((g for g in self.ctx.groups if g.id == group_id), None)
        if group is None:
            return
        for item_id in group.items:
            self.ctx.runner.stop(item_id)
        self._log_system(T.GRP_STOPPING.format(g=group.name))

    # ================================================================== #
    # Kaynak kullanımı, sağlık kontrolü, otomatik başlatma, istatistik
    # ================================================================== #
    def _monitor_tick(self) -> None:
        now = time.monotonic()
        running = self.ctx.runner.running_ids()
        pids = set()
        for item_id in running:
            card = self.cards.get(item_id)
            pid = self.ctx.runner.pid_of(item_id)
            if card is None or pid is None:
                continue
            pids.add(pid)
            usage = self._sampler.sample(pid)
            card.set_usage(usage.text() if usage else None)
            item = self.ctx.items_by_id.get(item_id)
            profile = item.profile_for(self.ctx.os_name) if item else None
            health = profile.health if profile else None
            if not health:
                continue
            st = self._health.setdefault(item_id, {"next": now + float(health.get("grace", 5)), "fails": 0, "busy": False})
            if st["busy"]:
                continue
            if now < st["next"]:
                if st["fails"] == 0 and card.health_badge.isHidden():
                    card.set_health("wait")
                continue
            st["busy"] = True

            def work(i=item_id, h=dict(health)) -> None:
                ok, msg = check_health(h)
                self._ui_signals.health.emit(i, ok, msg)

            threading.Thread(target=work, daemon=True, name=f"health-{item_id}").start()
        self._sampler.forget(pids)
        if hasattr(self, "_v16"):
            self._enforce_limits()

    def _on_health_result(self, item_id: str, ok: bool, msg: str) -> None:
        st = self._health.get(item_id)
        card = self.cards.get(item_id)
        item = self.ctx.items_by_id.get(item_id)
        profile = item.profile_for(self.ctx.os_name) if item else None
        if st is None or card is None or profile is None or not profile.health or not self.ctx.runner.is_running(item_id):
            return
        health = profile.health
        st["busy"] = False
        st["next"] = time.monotonic() + float(health.get("interval", 10))
        card.set_health("ok" if ok else "bad", msg)
        if ok:
            st["fails"] = 0
            return
        st["fails"] += 1
        limit = int(health.get("max_restarts", 3))
        if health.get("restart") and st["fails"] >= 2 and self._restarts.get(item_id, 0) < limit:
            self._restarts[item_id] = self._restarts.get(item_id, 0) + 1
            self.log_panel.append(item_id, "error", T.MON_HEALTH_RESTART.format(m=msg, n=self._restarts[item_id], t=limit))
            self.notify(item.name, T.MON_HEALTH_RESTART.format(m=msg, n=self._restarts[item_id], t=limit), error=True)
            self._pending_restart.add(item_id)
            self.ctx.runner.stop(item_id)

    def _autostart(self) -> None:
        for item in self.ctx.items:
            if not item.autostart or self.ctx.runner.is_running(item.id):
                continue
            if not self.ctx.check(item).ok:
                self.log_panel.append(item.id, "error", T.MON_AUTOSTART_SKIP)
                continue
            try:
                plan = self.ctx.plan(item)
            except LauncherError:
                continue
            if plan.findings or self.dry_run:
                self.log_panel.append(item.id, "error", T.MON_AUTOSTART_DANGER)
                continue
            self.log_panel.append(item.id, "info", T.MON_AUTOSTART)
            self.ctx.runner.launch(plan)

    # ================================================================== #
    # Yedekler, dışa/içe aktarma, ortak disk
    # ================================================================== #
    def show_backups(self) -> None:
        dlg = BackupDialog(self, self.ctx.root)
        if dlg.exec() == QDialog.DialogCode.Accepted and dlg.selected:
            self._config_write(lambda: backup.restore(self.ctx.root, dlg.selected))
            self.statusBar().showMessage(T.BK_RESTORED, 5000)

    def export_config(self) -> None:
        default = str(Path.home() / f"custom-launcher-{time.strftime('%Y%m%d')}.zip")
        path, _f = QFileDialog.getSaveFileName(self, T.BK_EXPORT, default, "Zip (*.zip)")
        if not path:
            return
        try:
            n = backup.export_zip(self.ctx.root, Path(path))
        except OSError as exc:
            show_error(self, T.BK_EXPORT, LauncherError(T.BK_FAILED, str(exc)))
            return
        self.statusBar().showMessage(T.BK_EXPORTED.format(n=n, p=path), 6000)

    def import_config(self) -> None:
        path, _f = QFileDialog.getOpenFileName(self, T.BK_IMPORT, str(Path.home()), "Zip (*.zip)")
        if not path:
            return
        answer = QMessageBox.question(self, T.BK_IMPORT, T.BK_IMPORT_CONFIRM)
        if answer != QMessageBox.StandardButton.Yes:
            return
        if self._config_write(lambda: backup.import_zip(self.ctx.root, Path(path))):
            self.statusBar().showMessage(T.BK_IMPORTED, 5000)

    def move_config_location(self) -> None:
        from .. import paths

        if self.ctx.root == paths.APP_DIR or os.environ.get("CUSTOM_LAUNCHER_HOME"):
            QMessageBox.information(self, T.BK_MOVE, T.BK_MOVE_PORTABLE.format(p=self.ctx.root))
            return
        folder = QFileDialog.getExistingDirectory(self, T.BK_MOVE, str(self.ctx.root))
        if not folder:
            return
        target = Path(folder)
        if target.name != "CustomLauncher":
            target = target / "CustomLauncher"
        answer = QMessageBox.question(self, T.BK_MOVE, T.BK_MOVE_CONFIRM.format(p=target))
        if answer != QMessageBox.StandardButton.Yes:
            return
        try:
            backup.move_config(self.ctx.root, target, paths.location_pointer())
        except (OSError, LauncherError) as exc:
            show_error(self, T.BK_MOVE, exc if isinstance(exc, LauncherError) else LauncherError(T.BK_FAILED, str(exc)))
            return
        QMessageBox.information(self, T.BK_MOVE, T.BK_MOVED.format(p=target))
        restart_app(self)

    # ================================================================== #
    # Görünüm / sıralama / tema
    # ================================================================== #
    def _fill_view_menu(self) -> None:
        m = self.view_menu
        m.clear()
        st = self.ctx.settings

        def section(title: str, key: str, current: str, options: list[tuple[str, str]]) -> None:
            m.addSection(title)
            group = QActionGroup(m)
            for value, label in options:
                act = m.addAction(label)
                act.setCheckable(True)
                act.setChecked(value == current)
                group.addAction(act)
                act.triggered.connect(lambda _c=False, k=key, v=value: self._set_view_setting(k, v))

        section(T.VIEW_LAYOUT, "view", st.view, [("grid", T.VIEW_GRID), ("compact", T.VIEW_COMPACT), ("list", T.VIEW_LIST)])
        section(T.VIEW_SORT, "sort", st.sort, [("favorites", T.SORT_FAVORITES), ("name", T.SORT_NAME),
                                               ("usage", T.SORT_USAGE), ("manual", T.SORT_MANUAL)])
        section(T.VIEW_THEME, "theme", st.theme, [("dark", T.THEME_DARK), ("light", T.THEME_LIGHT), ("auto", T.THEME_AUTO)])
        section(T.VIEW_CARD_SIZE, "card_scale", st.card_scale, [(0.85, T.SIZE_SMALL), (1.0, T.SIZE_NORMAL), (1.2, T.SIZE_LARGE)])
        section(T.VIEW_ACCENT, "accent", st.accent, [(k, getattr(T, f"ACCENT_{k.upper()}")) for k in
                                                     ("purple", "blue", "green", "orange", "pink", "red", "teal")])
        m.addSeparator()
        anim = m.addAction(T.VIEW_ANIMATIONS)
        anim.setCheckable(True)
        anim.setChecked(st.animations)
        anim.toggled.connect(lambda on: self._set_view_setting("animations", on))

    def _set_view_setting(self, key: str, value: str) -> None:
        try:
            self.ctx.config.set_setting(key, value)
        except LauncherError as err:
            show_error(self, "settings.json", err)
            return
        setattr(self.ctx.settings, key, value)
        self._config_hash = self._hash_config()  # kendi yazdığımız değişiklik için tam yeniden yükleme gerekmez
        if key in ("theme", "accent"):
            apply_theme(QApplication.instance(), self.ctx.app_dir, self.ctx.settings.theme, self.ctx.settings.accent,
                        self.ctx.settings.font_scale)
            for card in self.cards.values():
                card.set_item(card.item)
            self.log_panel._rerender()
        if key == "sort" and value == "manual":
            self.statusBar().showMessage(T.SORT_MANUAL_HINT, 6000)
        self._apply_filters()

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        if hasattr(self, "_relayout_timer"):
            self._relayout_timer.start()

    # ================================================================== #
    # Ayarlar penceresi (#81), ilk açılış sihirbazı (#19), yardım
    # ================================================================== #
    _EXAMPLE_IDS = {"windows-oyunu", "windows-game", "http-sunucu", "http-server", "localhost-8000",
                    "sistem-raporu", "system-report", "kucuk-resim-onbellegi", "thumbnail-cache"}

    def open_settings_dialog(self) -> None:
        dlg = SettingsDialog(self, self.ctx.config.raw_settings(), self.ctx.os_name)
        if dlg.exec() != QDialog.DialogCode.Accepted or dlg.result is None:
            return
        try:
            if dlg.autostart_wanted != system.autostart_enabled():
                system.set_autostart(dlg.autostart_wanted)
        except OSError as exc:
            show_error(self, T.SET_AUTOSTART, LauncherError(T.BK_FAILED, str(exc)))
        self._apply_settings(dlg.result, dlg.language_changed)

    def _apply_settings(self, data: dict, language_changed: bool) -> None:
        try:
            self.ctx.config.write_settings(data)
        except LauncherError as err:
            show_error(self, "settings.json", err)
            return
        if language_changed:
            self.statusBar().showMessage(T.LANG_RESTART, 3000)
            restart_app(self)
            return
        self.reload_config()
        apply_theme(QApplication.instance(), self.ctx.app_dir, self.ctx.settings.theme, self.ctx.settings.accent, self.ctx.settings.font_scale)
        self.log_panel._rerender()
        self.statusBar().showMessage(T.SET_SAVED, 4000)

    def open_setup_wizard(self) -> None:
        wiz = SetupWizard(self, self.ctx.config.raw_settings(), self.ctx.os_name,
                          lambda: self.scan_items("programs"), lambda: self.scan_items("games"),
                          lambda: self.scan_items("all"))
        accepted = wiz.exec() == QDialog.DialogCode.Accepted
        raw = self.ctx.config.raw_settings()
        if not accepted:
            raw["setup_done"] = True  # iptal edilse de bir daha otomatik açılmasın (⚙ menüsünden açılabilir)
            try:
                self.ctx.config.write_settings(raw)
            except LauncherError:
                pass
            return
        raw.update(wiz.settings_patch)
        if wiz.remove_examples:
            ids = {i.id for i in self.ctx.items if i.id in self._EXAMPLE_IDS}
            if ids:
                self._config_write(lambda: self.ctx.config.delete_items(ids))
            for g in list(self.ctx.groups):
                if g.id in ("gelistirme-modu", "dev-mode"):
                    self._config_write(lambda gid=g.id: self.ctx.config.delete_group(gid))
        self._apply_settings(raw, wiz.settings_patch.get("language") != self.ctx.config.raw_settings().get("language"))

    def show_help(self) -> None:
        box = QMessageBox(self)
        box.setWindowTitle(T.HELP_TITLE)
        box.setText(T.HELP_TEXT)
        box.exec()

    def show_stats(self) -> None:
        StatsDialog(self, self.ctx.history, {i.id: i.name for i in self.ctx.items}).exec()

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
        if hasattr(self, "disk_label"):
            self._update_disk_label()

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
        if not force_preview and not self.dry_run and hasattr(self, "_v16") and not self.prelaunch_ok(item_id):
            return  # süre sınırı / internet / bağımlılık bekleniyor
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
        if key == "clock":
            if rc == 0:
                QMessageBox.information(self, T.CLOCK_TITLE, T.CLOCK_DONE)
            else:
                show_error(self, T.CLOCK_TITLE, LauncherError(T.CLOCK_FAILED, text or f"exit {rc}"))
            return
        if key == "fast-startup":
            if rc == 0:
                QMessageBox.information(self, T.FS_TITLE, T.FS_DONE)
            else:
                show_error(self, T.FS_TITLE, system.explain_fast_startup_failure(rc))
            return
        if key == "reboot":
            if rc != 0:
                if self.ctx.os_name == "windows":
                    err = explain_windows_result(rc, getattr(self, "_reboot_err_file", Path("-")))
                else:
                    err = LauncherError(T.BOOT_FAILED, text or f"exit {rc}",
                                        T.BOOT_FAILED_HINT, code="reboot")
                if err:
                    show_error(self, T.BOOT_TITLE, err)
            return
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

    # ================================================================== #
    # Öğe ekleme / düzenleme / silme / sıralama
    # ================================================================== #
    def _config_write(self, fn) -> bool:
        """Yapılandırmayı değiştiren bir işlemi çalıştırır, sonra yeniden yükler."""
        try:
            fn()
        except LauncherError as err:
            show_error(self, "apps.json", err)
            return False
        self.reload_config()
        self._show_undo()
        return True

    def eventFilter(self, obj, event) -> bool:  # noqa: N802
        if event.type() == QEvent.Type.KeyPress and obj in (self.scroll, self.search):
            if self.handle_nav_key(event):
                return True
        return super().eventFilter(obj, event)

    def keyPressEvent(self, event) -> None:  # noqa: N802
        if not self.handle_nav_key(event):
            super().keyPressEvent(event)

    def _open_editor(self, raw: dict | None, title: str) -> dict | None:
        dlg = ItemEditorDialog(self, raw, self.ctx.settings.drives, self.ctx.os_name, title, self.ctx.items)
        return dlg.result_raw if dlg.exec() == QDialog.DialogCode.Accepted else None

    def new_item(self) -> None:
        raw = self._open_editor(None, T.ED_TITLE_NEW)
        if raw and self._config_write(lambda: self.ctx.config.add_items([raw])):
            self.statusBar().showMessage(T.MSG_SAVED.format(n=raw["name"]), 4000)

    def edit_item(self, item_id: str) -> None:
        raw = self.ctx.config.raw_item(item_id)
        if raw is None:
            return
        new = self._open_editor(raw, T.ED_TITLE_EDIT.format(n=raw.get("name", item_id)))
        if new and self._config_write(lambda: self.ctx.config.update_item(item_id, new)):
            self.statusBar().showMessage(T.MSG_SAVED.format(n=new["name"]), 4000)

    def duplicate_item(self, item_id: str) -> None:
        raw = self.ctx.config.raw_item(item_id)
        if raw is None:
            return
        raw["name"] = f"{raw.get('name', '')} (2)"
        raw["id"] = self.ctx.config.unique_id(raw.get("id", "oge"))
        raw.pop("favorite", None)
        new = self._open_editor(raw, T.ED_TITLE_NEW)
        if new:
            self._config_write(lambda: self.ctx.config.add_items([new]))

    def delete_item(self, item_id: str) -> None:
        item = self.ctx.items_by_id.get(item_id)
        if item is None:
            return
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Warning)
        box.setWindowTitle(T.DEL_TITLE)
        box.setText(T.DEL_TEXT.format(n=item.name))
        yes = box.addButton(T.DEL_YES, QMessageBox.ButtonRole.DestructiveRole)
        box.setDefaultButton(box.addButton(T.DLG_CANCEL, QMessageBox.ButtonRole.RejectRole))
        box.exec()
        if box.clickedButton() is yes:
            self._config_write(lambda: self.ctx.config.delete_item(item_id))

    def move_item(self, item_id: str, before_id: str) -> None:
        self._config_write(lambda: self.ctx.config.move_item(item_id, before_id))

    def _offer_mount_before_scan(self) -> None:
        """Tam taramadan önce bağlı olmayan diskleri (ör. Windows diski) bağlamayı önerir."""
        from ..core.platform import drive_status, mount_command

        pending = [(spec, mount_command(spec, self.ctx.os_name)) for spec in self.ctx.settings.drives.values()
                   if not drive_status(spec, self.ctx.os_name).mounted]
        pending = [(spec, cmd) for spec, cmd in pending if cmd]
        if not pending:
            return
        names = ", ".join(spec.display for spec, _cmd in pending)
        if QMessageBox.question(self, T.SCAN_TITLE_ALL, T.SCAN_MOUNT_ASK.format(d=names)) != QMessageBox.StandardButton.Yes:
            return
        import subprocess

        for spec, cmd in pending:
            try:
                cp = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
                self.log_panel.append("_sistem", "info" if cp.returncode == 0 else "error",
                                      (cp.stdout or cp.stderr).strip() or spec.display)
            except (OSError, subprocess.SubprocessError) as exc:
                self.log_panel.append("_sistem", "error", f"{spec.display}: {exc}")

    def scan_items(self, kind: str) -> None:
        os_name, drives = self.ctx.os_name, dict(self.ctx.settings.drives)
        if kind == "all":
            self._offer_mount_before_scan()
            title, fn = T.SCAN_TITLE_ALL, (lambda progress: full_scan(os_name, drives, progress))
        elif kind == "games":
            title, fn = T.SCAN_TITLE_GAMES, (lambda _progress: scan_games(os_name, drives))
        else:
            title, fn = T.SCAN_TITLE_PROGRAMS, (lambda _progress: scan_installed(os_name))
        dlg = ScanDialog(self, title, fn, self.ctx.items, os_name)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return

        def apply() -> None:
            if dlg.new_items:
                self.ctx.config.add_items(dlg.new_items)
            for item_id, profile in dlg.merges.items():
                raw = self.ctx.config.raw_item(item_id)
                if raw is not None:
                    raw.setdefault("profiles", {})[os_name] = profile
                    self.ctx.config.update_item(item_id, raw)

        if self._config_write(apply):
            self.statusBar().showMessage(T.MSG_ADDED.format(n=len(dlg.new_items), m=len(dlg.merges)), 6000)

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
            card.set_external(None)
            if hasattr(self, "_run_started"):
                self._run_started[item_id] = time.monotonic()
            self._health.pop(item_id, None)  # yeni süreç: sağlık kontrolü baştan (bekleme süresiyle)
        else:
            card.set_running(False)
            card.set_usage(None)
            card.set_health(None)
            self._health.pop(item_id, None)
            if item_id in self._pending_restart:
                self._pending_restart.discard(item_id)
                QTimer.singleShot(1500, lambda i=item_id: self.request_start(i))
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
        if self.ctx.groups:
            self._refresh_groups()

    def _on_error(self, item_id: str, err: LauncherError) -> None:
        name = self.ctx.items_by_id[item_id].name if item_id in self.ctx.items_by_id else item_id
        self.notify(name, err.title, error=True)
        item = self.ctx.items_by_id.get(item_id)
        profile = item.profile_for(self.ctx.os_name) if item else None
        if err.code == "exit_code" and profile and profile.restart_on_crash and self._restarts.get(item_id, 0) < 3:
            # Çöktü → sessizce yeniden başlat (en fazla 3 kez)
            self._restarts[item_id] = self._restarts.get(item_id, 0) + 1
            self._pending_restart.add(item_id)
            self.log_panel.append(item_id, "error", T.MON_CRASH_RESTART.format(n=self._restarts[item_id]))
            return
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
    # ================================================================== #
    # Sistem tepsisi, hızlı başlatıcı, tek örnek mesajları
    # ================================================================== #
    def _setup_tray(self) -> None:
        if not QSystemTrayIcon.isSystemTrayAvailable():
            return
        self.tray = QSystemTrayIcon(self.windowIcon() if not self.windowIcon().isNull()
                                    else QIcon(str(self.ctx.app_dir / "assets" / "icons" / "app.svg")), self)
        self.tray.setToolTip(T.WINDOW_TITLE)
        self.tray_menu = QMenu()
        self.tray_menu.aboutToShow.connect(self._fill_tray_menu)
        self.tray.setContextMenu(self.tray_menu)
        self.tray.activated.connect(self._on_tray_activated)
        self.tray.show()

    def _fill_tray_menu(self) -> None:
        m = self.tray_menu
        m.clear()
        m.addAction(T.TRAY_SHOW, self.show_from_tray)
        m.addAction(T.TRAY_QUICK, self.open_quick)
        favs = [i for i in self.ctx.items if i.favorite and i.profile_for(self.ctx.os_name)]
        if favs:
            sub = m.addMenu(T.FAVORITES_ONLY)
            for it in favs[:15]:
                sub.addAction(it.name, lambda _=False, i=it.id: self.request_start(i))
        if self.ctx.groups:
            sub = m.addMenu(T.GRP_BAND.rstrip(":"))
            for g in self.ctx.groups:
                sub.addAction(g.name, lambda _=False, gid=g.id: self.launch_group(gid))
        running = self.ctx.runner.running_ids()
        if running:
            sub = m.addMenu(T.TRAY_RUNNING.format(n=len(running)))
            for rid in running:
                name = self.ctx.items_by_id[rid].name if rid in self.ctx.items_by_id else rid
                sub.addAction(f"■ {name}", lambda _=False, i=rid: self.request_stop(i))
        m.addSeparator()
        m.addAction(T.TRAY_QUIT, self.quit_app)

    def _on_tray_activated(self, reason) -> None:
        if reason in (QSystemTrayIcon.ActivationReason.Trigger, QSystemTrayIcon.ActivationReason.DoubleClick):
            if self.isVisible() and not self.isMinimized():
                self.hide()
            else:
                self.show_from_tray()

    # ================================================================== #
    # Açılış animasyonu: pencere hafifçe belirir, kartlar sırayla gelir
    # ================================================================== #
    def show_animated(self) -> None:
        if not self.ctx.settings.animations:
            self.show()
            return
        # Pencere saydamlığı Wayland/offscreen'de desteklenmiyor (her karede uyarı basar); orada yalnızca kartlar canlanır.
        platform = QApplication.platformName().lower()
        if platform.startswith(("wayland", "offscreen", "minimal")):
            self.show()
        else:
            self.setWindowOpacity(0.0)
            self.show()
            fade = QPropertyAnimation(self, b"windowOpacity", self)
            fade.setDuration(320)
            fade.setStartValue(0.0)
            fade.setEndValue(1.0)
            fade.setEasingCurve(QEasingCurve.Type.OutCubic)
            fade.start(QPropertyAnimation.DeletionPolicy.DeleteWhenStopped)
        QTimer.singleShot(60, self._cascade_cards)

    def _cascade_cards(self) -> None:
        """Görünen ilk kartlar 35 ms arayla, soldan sağa / yukarıdan aşağı belirir."""
        visible = [self.flow.itemAt(i).widget() for i in range(self.flow.count())]
        visible = [c for c in visible if c is not None and c.isVisible()][:30]
        widgets = [self.group_band, self.recent_band, *visible]
        for idx, widget in enumerate(widgets):
            if not widget.isVisible():
                continue
            effect = QGraphicsOpacityEffect(widget)
            effect.setOpacity(0.0)
            widget.setGraphicsEffect(effect)
            anim = QPropertyAnimation(effect, b"opacity", widget)
            anim.setDuration(380)
            anim.setStartValue(0.0)
            anim.setEndValue(1.0)
            anim.setEasingCurve(QEasingCurve.Type.OutCubic)
            # Bittiğinde efekti kaldır: kalıcı efektler çizimi yavaşlatır ve metni bulanıklaştırabilir
            anim.finished.connect(lambda w=widget: w.setGraphicsEffect(None))
            QTimer.singleShot(idx * 35, lambda a=anim: a.start(QPropertyAnimation.DeletionPolicy.DeleteWhenStopped))

    def show_from_tray(self) -> None:
        self.showNormal()
        self.raise_()
        self.activateWindow()

    def open_quick(self) -> None:
        usage = {i.id: self.ctx.history.get(i.id).count for i in self.ctx.items}
        self.quick.open(self.ctx.items, self.ctx.groups, usage, self.ctx.os_name, self._resolve_target)

    def handle_instance_message(self, message: str) -> None:
        """İkinci kez çalıştırılan launcher'dan gelen istek (show / quick)."""
        if message == "quick":
            self.open_quick()
        else:
            self.show_from_tray()

    def quit_app(self) -> None:
        self._quitting = True
        if self.close():
            QApplication.quit()
        else:
            self._quitting = False

    # ================================================================== #
    # Diğer işletim sistemine yeniden başlat
    # ================================================================== #
    def reboot_to_other_os(self) -> None:
        other = "windows" if self.ctx.os_name == "linux" else "linux"
        try:
            if self.ctx.os_name == "linux":
                entry = find_windows_entry(self.ctx.settings.reboot_target)
                detail = T.BOOT_ENTRY.format(e=f"Boot{entry.entry_id} — {entry.label}")
            else:
                entry = None
                detail = T.BOOT_ENTRY.format(e=self.ctx.settings.reboot_target or T.BOOT_AUTO)
        except LauncherError as err:
            show_error(self, T.BOOT_TITLE, err)
            return
        running = self.ctx.runner.running_ids()
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Warning)
        box.setWindowTitle(T.BOOT_TITLE)
        box.setText(T.BOOT_CONFIRM.format(o=OS_LABELS[other]))
        info = detail + "\n\n" + T.BOOT_INFO
        if running:
            info += "\n\n" + T.BOOT_RUNNING.format(n=len(running))
        box.setInformativeText(info)
        yes = box.addButton(T.BOOT_YES.format(o=OS_LABELS[other]), QMessageBox.ButtonRole.DestructiveRole)
        box.setDefaultButton(box.addButton(T.DLG_CANCEL, QMessageBox.ButtonRole.RejectRole))
        box.exec()
        if box.clickedButton() is not yes:
            return
        self._log_system(T.BOOT_STARTING.format(o=OS_LABELS[other]))
        if self.ctx.os_name == "linux":
            self.ctx.runner.run_utility("reboot", linux_reboot_command(entry))
        else:
            script, err_file = windows_reboot_script(self.ctx.settings.reboot_target)
            self._reboot_err_file = err_file
            self.ctx.runner.run_utility("reboot", windows_reboot_command(script))

    def closeEvent(self, event: QCloseEvent) -> None:  # noqa: N802
        if self.tray is not None and self.ctx.settings.minimize_to_tray and not self._quitting:
            # Kapat → tepsiye küçült (çalışan uygulamalar ve otomatik görevler devam eder)
            event.ignore()
            self.hide()
            if not getattr(self, "_tray_hint_shown", False):
                self._tray_hint_shown = True
                self.tray.showMessage(T.WINDOW_TITLE, T.TRAY_HINT, QSystemTrayIcon.MessageIcon.Information, 4000)
            return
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
