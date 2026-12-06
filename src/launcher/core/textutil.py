"""Metin yardımcıları: Türkçe/aksan duyarsız sadeleştirme, bulanık (fuzzy) arama, ANSI → HTML."""

from __future__ import annotations

import html
import re
import unicodedata


def fold(text: str) -> str:
    """'Çöken Uygulama' → 'coken uygulama' (ı/İ/I → i, aksanlar atılır, küçük harf)."""
    text = text.replace("İ", "i").replace("I", "i").replace("ı", "i")
    text = unicodedata.normalize("NFKD", text)
    return "".join(c for c in text if not unicodedata.combining(c)).lower()


# --------------------------------------------------------------------------- #
# Bulanık arama
# --------------------------------------------------------------------------- #
def _subsequence(needle: str, hay: str) -> bool:
    it = iter(hay)
    return all(ch in it for ch in needle)


def _within_one_edit(a: str, b: str) -> bool:
    """a ile b arasında en fazla bir harf farkı (ekleme, silme, değiştirme, yer değiştirme)."""
    if abs(len(a) - len(b)) > 1:
        return False
    if len(a) > len(b):
        a, b = b, a
    i = j = diff = 0
    while i < len(a) and j < len(b):
        if a[i] == b[j]:
            i += 1
            j += 1
            continue
        diff += 1
        if diff > 1:
            return False
        if len(a) == len(b):
            if i + 1 < len(a) and a[i] == b[j + 1] and a[i + 1] == b[j]:  # yer değiştirme
                i += 2
                j += 2
                continue
            i += 1
        j += 1
    return diff + (len(b) - j) + (len(a) - i) <= 1


def fuzzy_score(query: str, name: str, extra: str = "") -> int | None:
    """Sorgu eşleşmiyorsa None; eşleşiyorsa yüksek = daha iyi.

    Her sözcük için en iyi eşleşme aranır: adın başı > ad sözcüğünün başı > adın içinde >
    açıklama/etiket içinde > harfler sırayla (vsc → VS Code) > tek harf yazım hatası (steem → steam).
    """
    words = fold(query).split()
    if not words:
        return 0
    name_f = fold(name)
    extra_f = fold(extra)
    tokens = re.findall(r"[a-z0-9]+", name_f) + re.findall(r"[a-z0-9]+", extra_f)
    initials = "".join(t[0] for t in re.findall(r"[a-z0-9]+", name_f))
    total = 0
    for w in words:
        if name_f.startswith(w):
            score = 100
        elif any(t.startswith(w) for t in re.findall(r"[a-z0-9]+", name_f)):
            score = 80
        elif w in name_f:
            score = 60
        elif w in extra_f:
            score = 40
        elif len(w) >= 2 and initials.startswith(w):
            score = 55
        elif len(w) >= 3 and _subsequence(w, name_f.replace(" ", "")):
            score = 30
        elif len(w) >= 4 and any(_within_one_edit(w, t[: len(w) + 1]) or _within_one_edit(w, t) for t in tokens):
            score = 20
        else:
            return None
        total += score
    return total - len(name_f) // 10  # eşit skorda kısa ad önde


# --------------------------------------------------------------------------- #
# ANSI renk kodları → HTML
# --------------------------------------------------------------------------- #
_ANSI = re.compile(r"\x1b\[([0-9;]*)m")
# Renk (SGR, "…m") dışındaki kaçış dizileri: imleç hareketi, satır silme, başlık vb.
_OTHER_ESC = re.compile(r"\x1b\[[0-9;?]*[A-Za-ln-z]|\x1b\][^\x07]*\x07|\x1b[()][A-Za-z0-9]")
_COLORS = ["#4b5563", "#ef4444", "#22c55e", "#eab308", "#3b82f6", "#a855f7", "#06b6d4", "#d1d5db"]
_BRIGHT = ["#6b7280", "#f87171", "#4ade80", "#facc15", "#60a5fa", "#c084fc", "#22d3ee", "#ffffff"]


def strip_ansi(text: str) -> str:
    return _OTHER_ESC.sub("", _ANSI.sub("", text))


def ansi_to_html(text: str) -> str:
    """Temel SGR kodlarını (renk, kalın) <span>'e çevirir; metni HTML için kaçışlar."""
    text = _OTHER_ESC.sub("", text)
    out: list[str] = []
    color: str | None = None
    bold = False
    pos = 0
    open_span = False

    def emit(chunk: str) -> None:
        if chunk:
            out.append(html.escape(chunk))

    for m in _ANSI.finditer(text):
        emit(text[pos:m.start()])
        pos = m.end()
        codes = [int(c) for c in m.group(1).split(";") if c.isdigit()] or [0]
        i = 0
        while i < len(codes):
            c = codes[i]
            if c == 0:
                color, bold = None, False
            elif c == 1:
                bold = True
            elif c == 22:
                bold = False
            elif 30 <= c <= 37:
                color = _COLORS[c - 30]
            elif 90 <= c <= 97:
                color = _BRIGHT[c - 90]
            elif c == 39:
                color = None
            elif c == 38 and i + 2 < len(codes) and codes[i + 1] == 5:  # 256 renk: yaklaşık
                n = codes[i + 2]
                color = (_COLORS + _BRIGHT)[n] if n < 16 else None
                i += 2
            elif c == 38 and i + 4 < len(codes) and codes[i + 1] == 2:  # 24 bit
                color = "#%02x%02x%02x" % tuple(codes[i + 2:i + 5])
                i += 4
            i += 1
        if open_span:
            out.append("</span>")
            open_span = False
        style = (f"color:{color};" if color else "") + ("font-weight:700;" if bold else "")
        if style:
            out.append(f'<span style="{style}">')
            open_span = True
    emit(text[pos:])
    if open_span:
        out.append("</span>")
    return "".join(out)


def has_ansi(text: str) -> bool:
    return "\x1b[" in text
