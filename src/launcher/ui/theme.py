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


def _light_palette() -> QPalette:
    p = QPalette()
    colors = {
        QPalette.ColorRole.Window: "#f4f5f9",
        QPalette.ColorRole.WindowText: "#1f2937",
        QPalette.ColorRole.Base: "#ffffff",
        QPalette.ColorRole.AlternateBase: "#f0f1f5",
        QPalette.ColorRole.ToolTipBase: "#ffffff",
        QPalette.ColorRole.ToolTipText: "#1f2937",
        QPalette.ColorRole.Text: "#1f2937",
        QPalette.ColorRole.Button: "#ffffff",
        QPalette.ColorRole.ButtonText: "#1f2937",
        QPalette.ColorRole.BrightText: "#e11d48",
        QPalette.ColorRole.Highlight: "#6366f1",
        QPalette.ColorRole.HighlightedText: "#ffffff",
        QPalette.ColorRole.Link: "#4f46e5",
        QPalette.ColorRole.PlaceholderText: "#9aa1b2",
    }
    for role, color in colors.items():
        p.setColor(role, QColor(color))
    for role in (QPalette.ColorRole.Text, QPalette.ColorRole.ButtonText, QPalette.ColorRole.WindowText):
        p.setColor(QPalette.ColorGroup.Disabled, role, QColor("#9aa1b2"))
    return p


def resolve_theme(theme: str) -> str:
    """'auto' → sistemin renk şemasına göre 'dark' veya 'light'."""
    if theme in ("dark", "light"):
        return theme
    try:
        from PySide6.QtCore import Qt
        from PySide6.QtGui import QGuiApplication

        return "light" if QGuiApplication.styleHints().colorScheme() == Qt.ColorScheme.Light else "dark"
    except (AttributeError, ImportError):
        return "dark"


def apply_theme(app: QApplication, root: Path, theme: str = "dark") -> str:
    """Tema seçimi: dark | light | auto (sistem renk şemasına uyar). Uygulanan temayı döndürür."""
    resolved = resolve_theme(theme)
    if resolved == "dark":
        apply_dark_theme(app, root)
        return resolved
    apply_dark_theme(app, root)  # stil ve yazı tipi ayarları ortak; ardından renkler değişir
    app.setPalette(_light_palette())
    try:
        app.setStyleSheet((root / "assets" / "themes" / "light.qss").read_text(encoding="utf-8"))
    except OSError as exc:
        log.warning("Açık tema okunamadı (%s).", exc)
    return resolved
