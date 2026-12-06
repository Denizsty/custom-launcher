"""Basit iki dilli (Türkçe / İngilizce) metin desteği.

Her kullanıcıya dönük metin kaynağında iki dille birlikte yazılır:

    _("Hedef bulunamadı: {p}", "Target not found: {p}", p=path)

Böylece ayrı bir çeviri kataloğuyla anahtar uyuşmazlığı yaşanmaz. Aktif dil
uygulama açılışında bir kez set_language() ile seçilir.
"""

from __future__ import annotations

import locale
import os

LANGUAGES = ("tr", "en")
LANGUAGE_NAMES = {"tr": "Türkçe", "en": "English"}

_lang = "tr"


def detect_system_language() -> str:
    """Sistem dili Türkçeyse 'tr', değilse 'en'."""
    candidates = [os.environ.get(v, "") for v in ("LC_ALL", "LC_MESSAGES", "LANG", "LANGUAGE")]
    try:
        candidates.append(locale.getlocale()[0] or "")
    except ValueError:
        pass
    for value in candidates:
        value = value.lower()
        if value.startswith("tr") or value.startswith("turkish"):
            return "tr"
        if value and value not in ("c", "posix", "c.utf-8"):
            return "en"
    return "en"


def resolve_language(setting: str | None) -> str:
    if setting in LANGUAGES:
        return setting
    return detect_system_language()


def set_language(lang: str) -> None:
    global _lang
    _lang = lang if lang in LANGUAGES else "en"


def get_language() -> str:
    return _lang


def _(tr: str, en: str, **kwargs) -> str:
    """Aktif dile göre metni seçer; kwargs varsa str.format uygular."""
    text = tr if _lang == "tr" else en
    return text.format(**kwargs) if kwargs else text
