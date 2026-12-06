"""İlk açılış sihirbazı (#19): dil ve tema → sürücüler → programları/oyunları içe aktar → ipuçları."""

from __future__ import annotations

from typing import Any

from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFormLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
    QWizard,
    QWizardPage,
)

from .. import strings as T
from .settings_dialog import DrivesTable


def _page(title: str, text: str) -> tuple[QWizardPage, QVBoxLayout]:
    page = QWizardPage()
    lay = QVBoxLayout(page)
    head = QLabel(title)
    head.setObjectName("WizardTitle")
    body = QLabel(text)
    body.setObjectName("WizardText")
    body.setWordWrap(True)
    lay.addWidget(head)
    lay.addWidget(body)
    lay.addSpacing(8)
    return page, lay


class SetupWizard(QWizard):
    """Sonuç: self.settings_patch (settings.json'a uygulanacak alanlar), self.remove_examples."""

    def __init__(self, parent: QWidget, raw_settings: dict[str, Any], os_name: str, scan_programs, scan_games,
                 scan_all=None):
        super().__init__(parent)
        self.setWindowTitle(T.WIZ_TITLE)
        self.setWizardStyle(QWizard.WizardStyle.ModernStyle)
        self.resize(820, 600)
        self.setButtonText(QWizard.WizardButton.NextButton, T.WIZ_NEXT)
        self.setButtonText(QWizard.WizardButton.BackButton, T.WIZ_BACK)
        self.setButtonText(QWizard.WizardButton.FinishButton, T.WIZ_FINISH)
        self.setButtonText(QWizard.WizardButton.CancelButton, T.DLG_CANCEL)
        self.settings_patch: dict[str, Any] = {}
        scan_all = scan_all or scan_games
        self.remove_examples = False

        # 1) Hoş geldin: dil + tema
        p1, l1 = _page(T.WIZ_WELCOME_TITLE, T.WIZ_WELCOME_TEXT)
        form = QFormLayout()
        self.language = QComboBox()
        for v, label in (("auto", T.SET_LANG_AUTO), ("tr", "Türkçe"), ("en", "English")):
            self.language.addItem(label, v)
        self.language.setCurrentIndex(max(self.language.findData(raw_settings.get("language", "auto")), 0))
        self.theme = QComboBox()
        for v, label in (("dark", T.THEME_DARK), ("light", T.THEME_LIGHT), ("auto", T.THEME_AUTO)):
            self.theme.addItem(label, v)
        self.theme.setCurrentIndex(max(self.theme.findData(raw_settings.get("theme", "dark")), 0))
        form.addRow(T.SET_LANGUAGE, self.language)
        form.addRow(T.VIEW_THEME, self.theme)
        l1.addLayout(form)
        l1.addStretch(1)
        self.addPage(p1)

        # 2) Sürücüler (otomatik algılanır)
        p2, l2 = _page(T.WIZ_DRIVES_TITLE, T.WIZ_DRIVES_TEXT)
        self.drives = DrivesTable(raw_settings.get("drives") or {}, os_name)
        self.drives.detect()
        l2.addWidget(self.drives, 1)
        self.addPage(p2)

        # 3) Programlar ve oyunlar
        p3, l3 = _page(T.WIZ_IMPORT_TITLE, T.WIZ_IMPORT_TEXT)
        b0 = QPushButton(T.ADD_SCAN_ALL)
        b0.setObjectName("Primary")
        b0.clicked.connect(scan_all)
        b2 = QPushButton(T.ADD_SCAN_GAMES)
        b2.clicked.connect(scan_games)
        b1 = QPushButton(T.ADD_SCAN_PROGRAMS)
        b1.clicked.connect(scan_programs)
        l3.addWidget(b0)
        l3.addWidget(b2)
        l3.addWidget(b1)
        self.remove_examples_cb = QCheckBox(T.WIZ_REMOVE_EXAMPLES)
        l3.addSpacing(12)
        l3.addWidget(self.remove_examples_cb)
        l3.addStretch(1)
        self.addPage(p3)

        # 4) İpuçları
        p4, l4 = _page(T.WIZ_DONE_TITLE, T.WIZ_DONE_TEXT)
        l4.addStretch(1)
        self.addPage(p4)

    def accept(self) -> None:  # noqa: D102
        self.settings_patch = {
            "language": self.language.currentData(),
            "theme": self.theme.currentData(),
            "drives": self.drives.drives(),
            "setup_done": True,
        }
        self.remove_examples = self.remove_examples_cb.isChecked()
        super().accept()
