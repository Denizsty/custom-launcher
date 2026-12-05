"""Karanlık tema: Fusion stili + koyu palet + QSS."""

from __future__ import annotations

import logging
from pathlib import Path

from PySide6.QtGui import QColor, QFont, QPalette
from PySide6.QtWidgets import QApplication

log = logging.getLogger("launcher.ui")


def apply_dark_theme(app: QApplication, root: Path) -> None:
    app.setStyle("Fusion")
    p = QPalette()
    colors = {
        QPalette.ColorRole.Window: "#111318",
        QPalette.ColorRole.WindowText: "#e6e8ee",
        QPalette.ColorRole.Base: "#1b1f28",
        QPalette.ColorRole.AlternateBase: "#161a21",
        QPalette.ColorRole.ToolTipBase: "#1d212a",
        QPalette.ColorRole.ToolTipText: "#e6e8ee",
        QPalette.ColorRole.Text: "#e6e8ee",
        QPalette.ColorRole.Button: "#232835",
        QPalette.ColorRole.ButtonText: "#e6e8ee",
        QPalette.ColorRole.BrightText: "#ff6b6b",
        QPalette.ColorRole.Highlight: "#3d5afe",
        QPalette.ColorRole.HighlightedText: "#ffffff",
        QPalette.ColorRole.Link: "#7c9cff",
        QPalette.ColorRole.PlaceholderText: "#6b7387",
    }
    for role, color in colors.items():
        p.setColor(role, QColor(color))
    for role in (QPalette.ColorRole.Text, QPalette.ColorRole.ButtonText, QPalette.ColorRole.WindowText):
        p.setColor(QPalette.ColorGroup.Disabled, role, QColor("#5d6476"))
    app.setPalette(p)

    font = QFont()
    font.setFamilies(["Ubuntu Sans", "Segoe UI Variable Text", "Segoe UI", "Noto Sans", "Cantarell"])
    font.setPointSizeF(10)
    font.setHintingPreference(QFont.HintingPreference.PreferNoHinting)
    app.setFont(font)

    qss = root / "assets" / "themes" / "dark.qss"
    try:
        app.setStyleSheet(qss.read_text(encoding="utf-8"))
    except OSError as exc:
        log.warning("Tema dosyası okunamadı (%s); yalnızca koyu palet kullanılıyor.", exc)
