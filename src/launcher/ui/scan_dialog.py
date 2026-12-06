"""Kurulu programları / oyun kütüphanelerini tarayıp seçilenleri apps.json'a ekleyen pencere."""

from __future__ import annotations

import threading
import unicodedata

from PySide6.QtCore import QObject, QSize, Qt, Signal
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from .. import strings as T
from ..core.models import AppItem, category_label
from ..core.scanner import Candidate, profile_key
from .icons import item_pixmap


def _fold(text: str) -> str:
    text = text.replace("ı", "i").replace("İ", "i")
    return "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c)).casefold()


class _Signals(QObject):
    done = Signal(object)


class ScanDialog(QDialog):
    """Sonuç: self.new_items (eklenecek ham öğeler), self.merges ({mevcut_id: profil})."""

    def __init__(self, parent: QWidget, title: str, scan_fn, existing: list[AppItem], os_name: str):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.resize(780, 620)
        self.os_name = os_name
        self.existing = existing
        self.new_items: list[dict] = []
        self.merges: dict[str, dict] = {}
        self._candidates: list[Candidate] = []

        lay = QVBoxLayout(self)
        self.info = QLabel(T.SCAN_RUNNING)
        lay.addWidget(self.info)
        self.filter = QLineEdit()
        self.filter.setPlaceholderText(T.SEARCH_PLACEHOLDER.split("(")[0].strip())
        self.filter.textChanged.connect(self._apply_filter)
        lay.addWidget(self.filter)
        self.tree = QTreeWidget()
        self.tree.setHeaderLabels([T.SCAN_COL_NAME, T.SCAN_COL_CATEGORY, T.SCAN_COL_SOURCE, T.SCAN_COL_STATE])
        self.tree.setIconSize(QSize(24, 24))
        self.tree.setRootIsDecorated(False)
        self.tree.setColumnWidth(0, 330)
        self.tree.setColumnWidth(1, 90)
        self.tree.setColumnWidth(2, 90)
        self.tree.itemChanged.connect(lambda *_: self._update_count())
        lay.addWidget(self.tree, 1)

        row = QHBoxLayout()
        all_btn = QPushButton(T.SCAN_SELECT_ALL)
        all_btn.clicked.connect(lambda: self._set_all(True))
        none_btn = QPushButton(T.SCAN_SELECT_NONE)
        none_btn.clicked.connect(lambda: self._set_all(False))
        row.addWidget(all_btn)
        row.addWidget(none_btn)
        row.addStretch(1)
        lay.addLayout(row)

        buttons = QDialogButtonBox()
        self.add_btn = QPushButton(T.SCAN_ADD.format(n=0))
        self.add_btn.setObjectName("Primary")
        self.add_btn.setEnabled(False)
        self.add_btn.clicked.connect(self._accept)
        cancel = QPushButton(T.DLG_CANCEL)
        cancel.clicked.connect(self.reject)
        buttons.addButton(self.add_btn, QDialogButtonBox.ButtonRole.AcceptRole)
        buttons.addButton(cancel, QDialogButtonBox.ButtonRole.RejectRole)
        lay.addWidget(buttons)

        self._sig = _Signals()
        self._sig.done.connect(self._populate)
        threading.Thread(target=lambda: self._sig.done.emit(self._safe(scan_fn)), daemon=True).start()

    @staticmethod
    def _safe(fn) -> list[Candidate] | str:
        try:
            return fn()
        except Exception as exc:  # noqa: BLE001
            return str(exc)

    def _classify(self, cand: Candidate) -> tuple[str, str | None]:
        """('new'|'exists'|'merge', birleştirilecek öğe kimliği)"""
        for item in self.existing:
            prof = item.profiles.get(cand.os_name)
            if prof and profile_key(prof.__dict__) == cand.key:
                return "exists", None
            if prof and prof.type == "url" and prof.target == cand.profile.get("target"):
                return "exists", None
        name = _fold(cand.name)
        for item in self.existing:
            if _fold(item.name) == name:
                return ("merge", item.id) if cand.os_name not in item.profiles else ("exists", None)
        return "new", None

    def _populate(self, result) -> None:
        if isinstance(result, str):
            self.info.setText(T.SCAN_FAILED.format(e=result))
            return
        self._candidates = result
        self.tree.blockSignals(True)
        for cand in result:
            state, merge_id = self._classify(cand)
            row = QTreeWidgetItem([cand.name, category_label(cand.category), cand.source,
                                   {"new": T.SCAN_NEW, "exists": T.SCAN_EXISTS, "merge": T.SCAN_MERGE}[state]])
            row.setData(0, Qt.ItemDataRole.UserRole, (cand, merge_id))
            row.setToolTip(0, f"{cand.description}\n{cand.profile.get('target')} {' '.join(cand.profile.get('args') or [])}")
            pix = item_pixmap(cand.icon, cand.profile.get("target"), 24, self.os_name)
            if pix is not None:
                row.setIcon(0, QIcon(pix))
            if state == "exists":
                row.setFlags(row.flags() & ~Qt.ItemFlag.ItemIsUserCheckable & ~Qt.ItemFlag.ItemIsEnabled)
            else:
                row.setFlags(row.flags() | Qt.ItemFlag.ItemIsUserCheckable)
                # Oyunlar ve birleştirmeler varsayılan seçili; uzun program listesinde kullanıcı seçsin
                row.setCheckState(0, Qt.CheckState.Checked if (cand.category == "Oyun" or state == "merge")
                                  else Qt.CheckState.Unchecked)
            self.tree.addTopLevelItem(row)
        self.tree.blockSignals(False)
        n_new = sum(1 for c in result if self._classify(c)[0] != "exists")
        self.info.setText(T.SCAN_RESULT.format(n=len(result), new=n_new))
        self._update_count()

    def _apply_filter(self, text: str) -> None:
        words = _fold(text).split()
        for i in range(self.tree.topLevelItemCount()):
            row = self.tree.topLevelItem(i)
            hay = _fold(" ".join(row.text(c) for c in range(3)))
            row.setHidden(not all(w in hay for w in words))

    def _set_all(self, on: bool) -> None:
        for i in range(self.tree.topLevelItemCount()):
            row = self.tree.topLevelItem(i)
            if not row.isHidden() and row.flags() & Qt.ItemFlag.ItemIsUserCheckable:
                row.setCheckState(0, Qt.CheckState.Checked if on else Qt.CheckState.Unchecked)

    def _checked(self) -> list[tuple[Candidate, str | None]]:
        out = []
        for i in range(self.tree.topLevelItemCount()):
            row = self.tree.topLevelItem(i)
            if row.flags() & Qt.ItemFlag.ItemIsUserCheckable and row.checkState(0) == Qt.CheckState.Checked:
                out.append(row.data(0, Qt.ItemDataRole.UserRole))
        return out

    def _update_count(self) -> None:
        n = len(self._checked())
        self.add_btn.setText(T.SCAN_ADD.format(n=n))
        self.add_btn.setEnabled(n > 0)

    def _accept(self) -> None:
        for cand, merge_id in self._checked():
            if merge_id:
                self.merges[merge_id] = cand.profile
            else:
                self.new_items.append(cand.to_item())
        self.accept()
