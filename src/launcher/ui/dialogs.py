"""Onay, önizleme ve hata pencereleri."""

from __future__ import annotations

import html

from PySide6.QtGui import QFont, QGuiApplication
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QLabel,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from .. import strings_tr as T
from ..core.errors import LauncherError
from ..core.runner import LaunchPlan


def _mono() -> QFont:
    f = QFont("DejaVu Sans Mono")
    f.setStyleHint(QFont.StyleHint.Monospace)
    return f


def confirm_dangerous(parent: QWidget, plan: LaunchPlan) -> bool:
    """Tehlikeli komut içeren planı çalıştırmadan önce açık onay ister."""
    box = QMessageBox(parent)
    box.setIcon(QMessageBox.Icon.Warning)
    box.setWindowTitle(T.DLG_DANGER_TITLE)
    reasons = "".join(f"<li>{html.escape(f.reason)}</li>" for f in plan.findings)
    box.setText(T.DLG_DANGER_TEXT.format(name=html.escape(plan.item_name)) + f"<ul>{reasons}</ul>")
    box.setInformativeText("Komutların tam listesi için 'Ayrıntıları Göster'e tıklayın.")
    box.setDetailedText(plan.describe())
    run = box.addButton(T.DLG_DANGER_RUN, QMessageBox.ButtonRole.DestructiveRole)
    cancel = box.addButton(T.DLG_CANCEL, QMessageBox.ButtonRole.RejectRole)
    box.setDefaultButton(cancel)
    box.exec()
    return box.clickedButton() is run


class PlanDialog(QDialog):
    """Dry-run önizlemesi. allow_run=True ise 'Şimdi Çalıştır' butonu da gösterilir."""

    def __init__(self, parent: QWidget, plan: LaunchPlan, allow_run: bool, note: str = ""):
        super().__init__(parent)
        self.setWindowTitle(T.DLG_PREVIEW_TITLE.format(name=plan.item_name))
        self.resize(760, 440)
        layout = QVBoxLayout(self)
        head = QLabel(
            "<b>Dry-run önizlemesi</b> — aşağıdaki adımlar <u>çalıştırılmadı</u>."
            + (f"<br><span style='color:#ff9f43'>{html.escape(note)}</span>" if note else "")
        )
        head.setWordWrap(True)
        layout.addWidget(head)
        text = QPlainTextEdit(plan.describe())
        text.setReadOnly(True)
        text.setFont(_mono())
        layout.addWidget(text, 1)

        buttons = QDialogButtonBox()
        copy = QPushButton(T.DLG_COPY)
        copy.clicked.connect(lambda: QGuiApplication.clipboard().setText(plan.describe()))
        buttons.addButton(copy, QDialogButtonBox.ButtonRole.ActionRole)
        if allow_run:
            run = QPushButton(T.DLG_RUN_NOW)
            run.setObjectName("Primary")
            run.clicked.connect(self.accept)
            buttons.addButton(run, QDialogButtonBox.ButtonRole.AcceptRole)
        close = QPushButton(T.DLG_CLOSE)
        close.clicked.connect(self.reject)
        buttons.addButton(close, QDialogButtonBox.ButtonRole.RejectRole)
        layout.addWidget(buttons)


def show_error(parent: QWidget, item_name: str, err: LauncherError, modal: bool = True) -> QMessageBox:
    """Hata penceresi. 'Logu Gör' butonuna basıldıysa box.property('show_log') True olur."""
    box = QMessageBox(parent)
    box.setIcon(QMessageBox.Icon.Critical)
    box.setWindowTitle(T.DLG_ERROR_TITLE.format(name=item_name))
    box.setText(f"<b>{html.escape(err.title)}</b>")
    info = html.escape(err.detail).replace("\n", "<br>")
    if err.hint:
        info += f"<br><br><b>Öneri:</b> {html.escape(err.hint)}"
    box.setInformativeText(info)
    log_btn = box.addButton(T.DLG_SHOW_LOG, QMessageBox.ButtonRole.ActionRole)
    box.addButton(T.DLG_CLOSE, QMessageBox.ButtonRole.RejectRole)
    box.setProperty("log_button", log_btn)
    if modal:
        box.exec()
    else:
        box.setModal(False)
        box.show()
    return box


def show_messages(parent: QWidget, title: str, errors: list[str], warnings: list[str]) -> None:
    dlg = QDialog(parent)
    dlg.setWindowTitle(title)
    dlg.resize(780, 420)
    layout = QVBoxLayout(dlg)
    lines: list[str] = []
    if errors:
        lines.append("HATALAR")
        lines.extend(f"✘ {e}" for e in errors)
    if warnings:
        if lines:
            lines.append("")
        lines.append("UYARILAR")
        lines.extend(f"⚠ {w}" for w in warnings)
    text = QPlainTextEdit("\n".join(lines) or "Sorun yok.")
    text.setReadOnly(True)
    text.setFont(_mono())
    layout.addWidget(text, 1)
    buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
    buttons.button(QDialogButtonBox.StandardButton.Close).setText(T.DLG_CLOSE)
    buttons.rejected.connect(dlg.reject)
    layout.addWidget(buttons)
    dlg.exec()
