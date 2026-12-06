"""Kullanım istatistikleri: son 14 günün çalışma süresi ve en çok kullanılan öğeler."""

from __future__ import annotations

from datetime import date

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QFont, QLinearGradient, QPainter
from PySide6.QtWidgets import QDialog, QDialogButtonBox, QLabel, QVBoxLayout, QWidget

from .. import strings as T
from ..core.history import History

_ACCENT_A, _ACCENT_B = QColor("#6366f1"), QColor("#8b5cf6")


def _fmt_minutes(seconds: float) -> str:
    minutes = int(seconds // 60)
    if minutes >= 60:
        return T.DUR_HOUR.format(h=minutes // 60, m=minutes % 60)
    return T.DUR_MIN.format(m=minutes)


class DailyChart(QWidget):
    """Günlük toplam çalışma süresi (dikey çubuklar)."""

    def __init__(self, days: list[tuple[str, dict[str, float]]], text_color: QColor):
        super().__init__()
        self.days = days
        self.text = text_color
        self.setMinimumHeight(200)

    def paintEvent(self, _event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        totals = [sum(d.values()) for _day, d in self.days]
        peak = max(totals) or 1
        w, h = self.width(), self.height()
        bottom, top = h - 26, 18
        slot = w / max(len(self.days), 1)
        bar_w = min(34.0, slot * 0.62)
        small = QFont(self.font())
        small.setPointSizeF(8)
        p.setFont(small)
        for i, ((day, _items), total) in enumerate(zip(self.days, totals)):
            x = i * slot + (slot - bar_w) / 2
            bh = (bottom - top) * total / peak
            rect = QRectF(x, bottom - bh, bar_w, max(bh, 2 if total else 0))
            grad = QLinearGradient(rect.topLeft(), rect.bottomLeft())
            grad.setColorAt(0, _ACCENT_B)
            grad.setColorAt(1, _ACCENT_A)
            p.setBrush(grad)
            p.setPen(Qt.PenStyle.NoPen)
            p.drawRoundedRect(rect, 5, 5)
            p.setPen(self.text)
            d = date.fromisoformat(day)
            p.drawText(QRectF(i * slot, bottom + 4, slot, 18), Qt.AlignmentFlag.AlignCenter, d.strftime("%d.%m"))
            if total >= 60:
                p.drawText(QRectF(i * slot, rect.top() - 16, slot, 14), Qt.AlignmentFlag.AlignCenter,
                           f"{total / 3600:.1f}h" if total >= 3600 else f"{total / 60:.0f}m")
        p.end()


class TopChart(QWidget):
    """En çok kullanılan öğeler (yatay çubuklar)."""

    def __init__(self, rows: list[tuple[str, float, int]], text_color: QColor):
        super().__init__()
        self.rows = rows
        self.text = text_color
        self.setMinimumHeight(28 * max(len(rows), 1) + 8)

    def paintEvent(self, _event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        peak = max((r[1] for r in self.rows), default=0) or 1
        label_w, w = 190, self.width()
        for i, (name, seconds, count) in enumerate(self.rows):
            y = 4 + i * 28
            p.setPen(self.text)
            p.drawText(QRectF(0, y, label_w - 10, 22), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                       p.fontMetrics().elidedText(name, Qt.TextElideMode.ElideRight, label_w - 12))
            bar = QRectF(label_w, y + 3, max((w - label_w - 150) * seconds / peak, 3), 16)
            grad = QLinearGradient(bar.topLeft(), bar.topRight())
            grad.setColorAt(0, _ACCENT_A)
            grad.setColorAt(1, _ACCENT_B)
            p.setBrush(grad)
            p.setPen(Qt.PenStyle.NoPen)
            p.drawRoundedRect(bar, 4, 4)
            p.setPen(self.text)
            p.drawText(QRectF(bar.right() + 8, y, 150, 22), Qt.AlignmentFlag.AlignVCenter,
                       f"{_fmt_minutes(seconds)} · {T.STATS_COUNT.format(n=count)}")
        p.end()


class StatsDialog(QDialog):
    def __init__(self, parent: QWidget, history: History, names: dict[str, str]):
        super().__init__(parent)
        self.setWindowTitle(T.ST_TITLE)
        self.resize(780, 620)
        text = self.palette().windowText().color()
        lay = QVBoxLayout(self)
        days = history.daily(14)
        total = sum(sum(d.values()) for _day, d in days)
        head = QLabel(T.ST_LAST14.format(t=_fmt_minutes(total)))
        head.setObjectName("SectionCount")
        lay.addWidget(head)
        lay.addWidget(DailyChart(days, text), 2)
        stats = history.all_stats()
        rows = sorted(((names.get(k, k), v.total_runtime_s, v.count) for k, v in stats.items() if v.count),
                      key=lambda r: (r[1], r[2]), reverse=True)[:10]
        title = QLabel(T.ST_TOP)
        title.setObjectName("SectionCount")
        lay.addWidget(title)
        if rows:
            lay.addWidget(TopChart(rows, text), 3)
        else:
            lay.addWidget(QLabel(T.ST_EMPTY))
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.button(QDialogButtonBox.StandardButton.Close).setText(T.DLG_CLOSE)
        buttons.rejected.connect(self.reject)
        lay.addWidget(buttons)
