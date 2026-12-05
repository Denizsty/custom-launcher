"""Uygulama kartı: ad, kategori, etiketler, canlı durum, istatistikler ve aksiyonlar."""

from __future__ import annotations

from datetime import datetime

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QContextMenuEvent
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QMenu,
    QPushButton,
    QSizePolicy,
    QToolButton,
    QVBoxLayout,
)

from .. import strings_tr as T
from ..core.history import ItemStats
from ..core.models import CATEGORY_ICONS, AppItem, Status
from ..core.platform import CheckResult

CARD_WIDTH = 326
CARD_HEIGHT = 244

# QSS seçicileri için ASCII kategori anahtarları (#Card[cat="oyun"] …)
CATEGORY_KEYS = {"Oyun": "oyun", "Araç": "arac", "Proje": "proje", "Sunucu": "sunucu", "Script": "script", "Web": "web"}


def _fmt_duration(seconds: float) -> str:
    seconds = int(seconds)
    if seconds < 60:
        return f"{seconds} sn"
    minutes, _ = divmod(seconds, 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours} sa {minutes} dk" if hours else f"{minutes} dk"


def _fmt_ago(dt: datetime | None) -> str:
    if dt is None:
        return "hiç"
    delta = (datetime.now() - dt).total_seconds()
    if delta < 60:
        return "az önce"
    if delta < 3600:
        return f"{int(delta // 60)} dk önce"
    if delta < 86400:
        return f"{int(delta // 3600)} sa önce"
    if delta < 7 * 86400:
        return f"{int(delta // 86400)} gün önce"
    return dt.strftime("%d.%m.%Y")


class AppCard(QFrame):
    start_requested = Signal(str)
    stop_requested = Signal(str)
    mount_requested = Signal(str)
    log_requested = Signal(str)
    config_requested = Signal(str)
    favorite_toggled = Signal(str, bool)
    preview_requested = Signal(str)
    open_folder_requested = Signal(str)

    def __init__(self, item: AppItem):
        super().__init__()
        self.setObjectName("Card")
        self.setFixedSize(QSize(CARD_WIDTH, CARD_HEIGHT))
        self.item = item
        self._check = CheckResult(Status.READY)
        self._running = False
        self._starting = False
        self._runtime_error: str | None = None
        self._dry_run = False
        self._build()
        self.set_item(item)

    # ------------------------------------------------------------------ #
    def _build(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(16, 14, 16, 14)
        root.setSpacing(7)

        top = QHBoxLayout()
        top.setSpacing(10)
        self.icon_label = QLabel()
        self.icon_label.setObjectName("IconTile")
        self.icon_label.setFixedSize(42, 42)
        self.icon_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.title = QLabel()
        self.title.setObjectName("CardTitle")
        self.title.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.star = QToolButton()
        self.star.setObjectName("StarButton")
        self.star.setText("★")
        self.star.setCheckable(True)
        self.star.setToolTip(T.FAV_TIP)
        self.star.setCursor(Qt.CursorShape.PointingHandCursor)
        self.star.clicked.connect(lambda checked: self.favorite_toggled.emit(self.item.id, checked))
        top.addWidget(self.icon_label)
        top.addWidget(self.title, 1)
        top.addWidget(self.star)
        root.addLayout(top)

        chips = QHBoxLayout()
        chips.setSpacing(4)
        self.category_chip = QLabel()
        self.category_chip.setObjectName("CategoryChip")
        chips.addWidget(self.category_chip)
        self.tag_labels: list[QLabel] = []
        self.chips_layout = chips
        chips.addStretch(1)
        root.addLayout(chips)

        self.desc = QLabel()
        self.desc.setObjectName("CardDesc")
        self.desc.setWordWrap(True)
        self.desc.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
        self.desc.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Expanding)
        root.addWidget(self.desc, 1)

        status_row = QHBoxLayout()
        self.status_badge = QLabel()
        self.status_badge.setObjectName("StatusBadge")
        status_row.addWidget(self.status_badge)
        status_row.addStretch(1)
        root.addLayout(status_row)

        self.meta = QLabel()
        self.meta.setObjectName("CardMeta")
        root.addWidget(self.meta)

        actions = QHBoxLayout()
        actions.setSpacing(6)
        self.primary = QPushButton(T.BTN_START)
        self.primary.setObjectName("Primary")
        self.primary.setCursor(Qt.CursorShape.PointingHandCursor)
        self.primary.clicked.connect(self._on_primary)
        self.log_btn = QPushButton(T.BTN_LOG)
        self.log_btn.clicked.connect(lambda: self.log_requested.emit(self.item.id))
        self.cfg_btn = QPushButton(T.BTN_CONFIG)
        self.cfg_btn.setToolTip(T.BTN_CONFIG_TIP)
        self.cfg_btn.setFixedWidth(38)
        self.cfg_btn.clicked.connect(lambda: self.config_requested.emit(self.item.id))
        actions.addWidget(self.primary, 1)
        actions.addWidget(self.log_btn)
        actions.addWidget(self.cfg_btn)
        root.addLayout(actions)

    # ------------------------------------------------------------------ #
    def set_item(self, item: AppItem) -> None:
        self.item = item
        self.icon_label.setText(item.icon or CATEGORY_ICONS.get(item.category, "•"))
        self.title.setText(item.name)
        self.title.setToolTip(f"{item.name}\nKimlik: {item.id}")
        self.star.setChecked(item.favorite)
        self.setProperty("favorite", "true" if item.favorite else "false")
        self.category_chip.setText(item.category)
        for lbl in self.tag_labels:
            self.chips_layout.removeWidget(lbl)
            lbl.deleteLater()
        self.tag_labels = []
        for tag in item.tags[:3]:
            lbl = QLabel(f"#{tag}")
            lbl.setObjectName("TagChip")
            self.chips_layout.insertWidget(self.chips_layout.count() - 1, lbl)
            self.tag_labels.append(lbl)
        if len(item.tags) > 3:
            more = QLabel(f"+{len(item.tags) - 3}")
            more.setObjectName("TagChip")
            more.setToolTip(", ".join(item.tags))
            self.chips_layout.insertWidget(self.chips_layout.count() - 1, more)
            self.tag_labels.append(more)
        self.desc.setText(item.description or "—")
        self.desc.setToolTip(item.description)
        self.setProperty("cat", CATEGORY_KEYS.get(item.category, "arac"))
        # Özellik seçicileri (#Card[cat=…] #IconTile) alt widget'larda da yeniden uygulanmalı
        for w in (self, self.icon_label, self.category_chip):
            self._repolish(w)

    def set_check(self, check: CheckResult) -> None:
        self._check = check
        self._refresh()

    def set_running(self, running: bool, starting: bool = False) -> None:
        self._running = running
        self._starting = starting
        if running or starting:
            self._runtime_error = None
        self._refresh()

    def set_runtime_error(self, message: str | None) -> None:
        self._runtime_error = message
        self._refresh()

    def set_dry_run(self, on: bool) -> None:
        self._dry_run = on
        self._refresh()

    def set_stats(self, stats: ItemStats) -> None:
        if stats.count == 0:
            self.meta.setText("Henüz çalıştırılmadı")
            self.meta.setToolTip("")
            return
        parts = [f"{stats.count} kez", _fmt_ago(stats.last_run_dt)]
        if stats.avg_launch_ms is not None:
            parts.append(f"açılış ~{stats.avg_launch_ms / 1000:.1f} sn")
        if stats.total_runtime_s >= 1:
            parts.append(f"toplam {_fmt_duration(stats.total_runtime_s)}")
        self.meta.setText(" · ".join(parts))
        tip = [
            f"Kullanım sayısı: {stats.count}",
            f"Son çalıştırma: {stats.last_run_dt.strftime('%d.%m.%Y %H:%M') if stats.last_run_dt else '-'}",
            f"Son açılış süresi: {stats.last_launch_ms or 0:.0f} ms",
            f"Toplam çalışma süresi: {_fmt_duration(stats.total_runtime_s)}",
            f"Son çıkış kodu: {stats.last_exit_code if stats.last_exit_code is not None else '-'}",
            f"Başarısız çalıştırma: {stats.failures}",
        ]
        self.meta.setToolTip("\n".join(tip))

    # ------------------------------------------------------------------ #
    def _effective(self) -> tuple[Status, str]:
        if self._starting:
            return Status.STARTING, "Başlatılıyor…"
        if self._running:
            return Status.RUNNING, "Çalışıyor"
        if self._runtime_error and self._check.status == Status.READY:
            return Status.ERROR, self._runtime_error
        return self._check.status, self._check.message

    def _refresh(self) -> None:
        status, message = self._effective()
        self.status_badge.setText(f"● {status.label}")
        self.status_badge.setProperty("status", status.value)
        tip = message
        if self._check.warnings:
            tip += "\n\n⚠ " + "\n⚠ ".join(self._check.warnings)
            if status == Status.READY:
                self.status_badge.setText(f"● {status.label}  ⚠")
        self.status_badge.setToolTip(tip.strip())
        self._repolish(self.status_badge)

        btn = self.primary
        if status in (Status.RUNNING, Status.STARTING):
            btn.setText(T.BTN_STOP)
            btn.setObjectName("Danger")
            btn.setEnabled(True)
            btn.setToolTip("")
        elif status == Status.UNMOUNTED and self._check.unmounted_drive and self._check.unmounted_drive.device:
            btn.setText(T.BTN_MOUNT)
            btn.setObjectName("Mount")
            btn.setEnabled(True)
            btn.setToolTip(message)
        else:
            startable = self._check.status == Status.READY
            btn.setText(T.BTN_PREVIEW if self._dry_run else T.BTN_START)
            btn.setObjectName("Primary")
            # Dry-run'da hatalı öğe de önizlenebilir (neyin çalışacağını görmek için).
            btn.setEnabled(startable or (self._dry_run and self._check.status != Status.NO_PROFILE))
            btn.setToolTip("" if startable else message)
        self._repolish(btn)

    def _on_primary(self) -> None:
        status, _ = self._effective()
        if status in (Status.RUNNING, Status.STARTING):
            self.stop_requested.emit(self.item.id)
        elif self.primary.objectName() == "Mount":
            self.mount_requested.emit(self.item.id)
        else:
            self.start_requested.emit(self.item.id)

    def contextMenuEvent(self, event: QContextMenuEvent) -> None:  # noqa: N802
        menu = QMenu(self)
        menu.addAction(T.MENU_PREVIEW, lambda: self.preview_requested.emit(self.item.id))
        menu.addAction(T.MENU_OPEN_FOLDER, lambda: self.open_folder_requested.emit(self.item.id))
        menu.addSeparator()
        fav = menu.addAction("Favorilerden çıkar" if self.item.favorite else "Favorilere ekle")
        fav.triggered.connect(lambda: self.favorite_toggled.emit(self.item.id, not self.item.favorite))
        menu.addAction(T.BTN_LOG, lambda: self.log_requested.emit(self.item.id))
        menu.addAction("Yapılandırmayı aç", lambda: self.config_requested.emit(self.item.id))
        menu.exec(event.globalPos())

    @staticmethod
    def _repolish(widget) -> None:
        widget.style().unpolish(widget)
        widget.style().polish(widget)
