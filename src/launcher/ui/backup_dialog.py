"""Yedek listesi ve geri yükleme penceresi."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from .. import strings as T
from ..core.backup import list_snapshots


class BackupDialog(QDialog):
    """Sonuç: self.selected (geri yüklenecek yedek dosyası) veya None."""

    def __init__(self, parent: QWidget, root: Path):
        super().__init__(parent)
        self.setWindowTitle(T.BK_TITLE)
        self.resize(560, 460)
        self.selected: Path | None = None
        lay = QVBoxLayout(self)
        info = QLabel(T.BK_INFO)
        info.setWordWrap(True)
        lay.addWidget(info)
        self.list = QListWidget()
        for snap in list_snapshots(root):
            reason = snap.path.stem.split("-", 3)[-1] if snap.path.stem.count("-") >= 3 else "auto"
            label = {"auto": T.BK_AUTO, "before-restore": T.BK_BEFORE_RESTORE,
                     "before-import": T.BK_BEFORE_IMPORT}.get(reason, reason)
            row = QListWidgetItem(f"{snap.when.strftime('%d.%m.%Y %H:%M:%S')}   ·   "
                                  f"{T.ITEMS_COUNT.format(n=snap.items)}   ·   {label}")
            row.setData(Qt.ItemDataRole.UserRole, str(snap.path))
            self.list.addItem(row)
        if not self.list.count():
            self.list.addItem(T.BK_EMPTY)
            self.list.setEnabled(False)
        lay.addWidget(self.list, 1)
        buttons = QDialogButtonBox()
        self.restore_btn = QPushButton(T.BK_RESTORE)
        self.restore_btn.setObjectName("Primary")
        self.restore_btn.setEnabled(False)
        self.restore_btn.clicked.connect(self._restore)
        close = QPushButton(T.DLG_CLOSE)
        close.clicked.connect(self.reject)
        buttons.addButton(self.restore_btn, QDialogButtonBox.ButtonRole.AcceptRole)
        buttons.addButton(close, QDialogButtonBox.ButtonRole.RejectRole)
        lay.addWidget(buttons)
        self.list.currentItemChanged.connect(
            lambda cur, _p: self.restore_btn.setEnabled(bool(cur and cur.data(Qt.ItemDataRole.UserRole))))
        self.list.itemDoubleClicked.connect(lambda _i: self._restore())

    def _restore(self) -> None:
        cur = self.list.currentItem()
        if cur and cur.data(Qt.ItemDataRole.UserRole):
            self.selected = Path(cur.data(Qt.ItemDataRole.UserRole))
            self.accept()
