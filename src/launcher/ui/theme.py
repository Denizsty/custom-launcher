"""Karanlık tema: Fusion stili + koyu palet + QSS."""

from __future__ import annotations

import logging
import re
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


# Vurgu renkleri: (ana, ikincil/koyu, açık) — mor varsayılan tema renkleridir
ACCENTS = {
    "purple": ("#8b5cf6", "#6366f1", "#a78bfa"),
    "blue": ("#3b82f6", "#2563eb", "#93c5fd"),
    "green": ("#10b981", "#059669", "#6ee7b7"),
    "orange": ("#f97316", "#ea580c", "#fdba74"),
    "pink": ("#ec4899", "#db2777", "#f9a8d4"),
    "red": ("#ef4444", "#dc2626", "#fca5a5"),
    "teal": ("#14b8a6", "#0d9488", "#5eead4"),
}


def _rgb(hex_color: str) -> str:
    h = hex_color.lstrip("#")
    return ", ".join(str(int(h[i:i + 2], 16)) for i in (0, 2, 4))


def customize_qss(qss: str, accent: str, font_scale: float) -> str:
    """QSS'teki mor vurgu tonlarını seçilen renkle, tüm pt boyutlarını çarpanla değiştirir."""
    if accent in ACCENTS and accent != "purple":
        main, second, light = ACCENTS[accent]
        for old, new in (("#8b5cf6", main), ("#9b70f8", main), ("#6366f1", second), ("#7477f5", second),
                         ("#5b50e0", second), ("#4f46e5", second), ("#7c7ff7", main), ("#a78bfa", light),
                         ("#c4b5fd", light), ("#b4b8ff", light)):
            qss = qss.replace(old, new).replace(old.upper(), new)
        qss = qss.replace("rgba(139, 92, 246", f"rgba({_rgb(main)}").replace("rgba(99, 102, 241", f"rgba({_rgb(second)}")
    if abs(font_scale - 1.0) > 0.01:
        qss = re.sub(r"(\d+(?:\.\d+)?)pt", lambda m: f"{float(m.group(1)) * font_scale:.1f}pt", qss)
    return qss


def apply_theme(app: QApplication, root: Path, theme: str = "dark", accent: str = "purple",
                font_scale: float = 1.0) -> str:
    """Tema seçimi: dark | light | auto (sistem renk şemasına uyar). Uygulanan temayı döndürür."""
    resolved = resolve_theme(theme)
    apply_dark_theme(app, root)  # stil, palet ve yazı tipi ayarları; açık temada renkler aşağıda değişir
    if resolved == "light":
        app.setPalette(_light_palette())
    name = "dark.qss" if resolved == "dark" else "light.qss"
    try:
        qss = (root / "assets" / "themes" / name).read_text(encoding="utf-8")
    except OSError as exc:
        log.warning("Tema okunamadı (%s).", exc)
        return resolved
    app.setStyleSheet(customize_qss(qss, accent, font_scale))
    if abs(font_scale - 1.0) > 0.01:
        font = app.font()
        font.setPointSizeF(10 * font_scale)
        app.setFont(font)
    return resolved
