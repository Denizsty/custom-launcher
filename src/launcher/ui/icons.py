"""Kart ikonları: resim dosyası / kapak görseli, sistem ikon teması adı, exe ikonu veya emoji.

apps.json'daki `icon` alanı:
  * "⛏"                         → emoji (metin olarak gösterilir)
  * "/yol/kapak.jpg", "C:/x.ico" → resim dosyası (kapaklar kare olarak kırpılır)
  * "org.vinegarhq.Sober"       → Linux ikon teması adı (.desktop dosyalarındaki Icon=)
  * boş                         → Windows'ta hedef exe'nin ikonu, yoksa kategori emojisi
"""

from __future__ import annotations

import os
import re

from PySide6.QtCore import QFileInfo, QRect, QSize, Qt
from PySide6.QtGui import QIcon, QPainter, QPainterPath, QPixmap
from PySide6.QtWidgets import QFileIconProvider

_IMAGE_EXT = (".png", ".jpg", ".jpeg", ".svg", ".ico", ".webp", ".bmp", ".xpm")
_cache: dict[tuple[str, int], QPixmap | None] = {}
_provider: QFileIconProvider | None = None


def _looks_like_path(text: str) -> bool:
    return "/" in text or "\\" in text or text.lower().endswith(_IMAGE_EXT)


def _is_emoji(text: str) -> bool:
    return len(text) <= 3 and not re.fullmatch(r"[\w.\-]+", text)


def _rounded(pix: QPixmap, size: int, radius: int) -> QPixmap:
    """Resmi kare kırpıp köşelerini yuvarlar (kapak görselleri için)."""
    scaled = pix.scaled(QSize(size, size), Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                        Qt.TransformationMode.SmoothTransformation)
    x = (scaled.width() - size) // 2
    y = (scaled.height() - size) // 2
    out = QPixmap(size, size)
    out.fill(Qt.GlobalColor.transparent)
    p = QPainter(out)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    path = QPainterPath()
    path.addRoundedRect(0, 0, size, size, radius, radius)
    p.setClipPath(path)
    p.drawPixmap(QRect(0, 0, size, size), scaled, QRect(x, y, size, size))
    p.end()
    return out


def item_pixmap(icon: str | None, target: str | None, size: int, os_name: str) -> QPixmap | None:
    """Gösterilecek resmi döndürür; emoji kullanılacaksa None."""
    key = (f"{icon}|{target}|{os_name}", size)
    if key in _cache:
        return _cache[key]
    pix: QPixmap | None = None
    if icon and not _is_emoji(icon):
        if _looks_like_path(icon):
            path = os.path.expandvars(os.path.expanduser(icon))
            if os.path.isfile(path):
                raw = QPixmap(path)
                if raw.isNull():  # ör. .ico çoklu boyut
                    raw = QIcon(path).pixmap(size * 2, size * 2)
                if not raw.isNull():
                    # Kapak/fotoğraf ise kırp; küçük ikonlar olduğu gibi kalsın
                    pix = _rounded(raw, size, 10) if raw.width() > 96 or raw.height() > 96 else raw.scaled(
                        QSize(size, size), Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
        else:
            themed = QIcon.fromTheme(icon)
            if not themed.isNull():
                pix = themed.pixmap(size, size)
    elif not icon and os_name == "windows" and target and target.lower().endswith(".exe") and os.path.isfile(target):
        global _provider
        _provider = _provider or QFileIconProvider()
        exe_icon = _provider.icon(QFileInfo(target))
        if not exe_icon.isNull():
            pix = exe_icon.pixmap(size, size)
    if pix is not None and pix.isNull():
        pix = None
    _cache[key] = pix
    return pix


def clear_cache() -> None:
    _cache.clear()
