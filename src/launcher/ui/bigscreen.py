"""Büyük ekran (TV) modu: tam ekran, büyük karolar; klavye veya oyun koluyla gezinme.

Tuşlar: ← → ↑ ↓ gez · Enter / A başlat (çalışıyorsa öne getir) · X durdur · Y favori
        LB / RB ya da Tab sekme değiştir · Esc / B / Start çık
"""

from __future__ import annotations

from datetime import datetime

from PySide6.QtCore import QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QKeyEvent, QLinearGradient, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QGridLayout, QHBoxLayout, QLabel, QScrollArea, QVBoxLayout, QWidget

from .. import strings as T
from ..core.models import CATEGORY_ICONS
from .icons import item_pixmap

TILE_W, TILE_H = 230, 300


class Tile(QWidget):
    def __init__(self, title: str, pixmap, emoji: str, sub: str = ""):
        super().__init__()
        self.setFixedSize(QSize(TILE_W, TILE_H))
        self.title, self.pixmap, self.emoji, self.sub = title, pixmap, emoji, sub
        self.focused = False
        self.running = False

    def paintEvent(self, _e) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(8, 8, self.width() - 16, self.height() - 16)
        if self.focused:  # odaktaki karo büyür ve parlar
            r = QRectF(2, 2, self.width() - 4, self.height() - 4)
        path = QPainterPath()
        path.addRoundedRect(r, 18, 18)
        g = QLinearGradient(r.topLeft(), r.bottomLeft())
        g.setColorAt(0, QColor("#1d2133" if self.focused else "#161a26"))
        g.setColorAt(1, QColor("#121520"))
        p.fillPath(path, g)
        p.setPen(QPen(QColor("#8b5cf6") if self.focused else QColor("#262c3d"), 3 if self.focused else 1))
        p.drawPath(path)
        art = QRectF(r.left() + 18, r.top() + 18, r.width() - 36, r.width() - 36)
        if self.pixmap is not None and not self.pixmap.isNull():
            p.save()
            clip = QPainterPath()
            clip.addRoundedRect(art, 12, 12)
            p.setClipPath(clip)
            pm = self.pixmap.scaled(art.size().toSize(), Qt.AspectRatioMode.KeepAspectRatio,
                                    Qt.TransformationMode.SmoothTransformation)
            p.drawPixmap(int(art.center().x() - pm.width() / 2), int(art.center().y() - pm.height() / 2), pm)
            p.restore()
        else:
            f = QFont(self.font())
            f.setPointSizeF(64)
            p.setFont(f)
            p.setPen(QColor("#c9cee0"))
            p.drawText(art, Qt.AlignmentFlag.AlignCenter, self.emoji)
        p.setPen(QColor("#ffffff"))
        f = QFont(self.font())
        f.setPointSizeF(14)
        f.setBold(True)
        p.setFont(f)
        line = QFontMetricsF(f).lineSpacing()
        text_rect = QRectF(r.left() + 14, art.bottom() + 10, r.width() - 28, line * 2 + 2)  # en çok 2 satır
        p.save()
        p.setClipRect(text_rect)
        p.drawText(text_rect, Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop | Qt.TextFlag.TextWordWrap,
                   self.title)
        p.restore()
        if self.running or self.sub:
            f.setPointSizeF(10.5)
            f.setBold(False)
            p.setFont(f)
            p.setPen(QColor("#60a5fa") if self.running else QColor("#8d94ab"))
            p.drawText(QRectF(r.left(), r.bottom() - 30, r.width(), 22), Qt.AlignmentFlag.AlignCenter,
                       T.BIG_RUNNING if self.running else self.sub)
        p.end()


class BigScreen(QWidget):
    """MainWindow'dan beslenir: items/groups listesi ve başlatma geri çağrıları."""

    closed = Signal()

    TABS = ("games", "favorites", "all", "modes")

    def __init__(self, window):
        super().__init__(None, Qt.WindowType.Window)
        self.win = window
        self.setObjectName("BigScreen")
        self.setWindowTitle("Custom Launcher — " + T.BIG_TITLE)
        self.tab = 0
        self.index = 0
        self.entries: list[tuple[str, str]] = []  # (tür, kimlik)
        self.tiles: list[Tile] = []
        self._cols = 5

        lay = QVBoxLayout(self)
        lay.setContentsMargins(60, 36, 60, 28)
        lay.setSpacing(18)
        top = QHBoxLayout()
        self.title = QLabel("Custom Launcher")
        self.title.setObjectName("BigTitle")
        self.tab_labels: list[QLabel] = []
        top.addWidget(self.title)
        top.addSpacing(40)
        for name in (T.BIG_TAB_GAMES, T.BIG_TAB_FAVORITES, T.BIG_TAB_ALL, T.BIG_TAB_MODES):
            lbl = QLabel(name)
            lbl.setObjectName("BigTab")
            self.tab_labels.append(lbl)
            top.addWidget(lbl)
        top.addStretch(1)
        self.clock = QLabel()
        self.clock.setObjectName("BigClock")
        top.addWidget(self.clock)
        lay.addLayout(top)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.scroll.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.grid_host = QWidget()
        self.grid_host.setObjectName("BigGrid")
        self.grid = QGridLayout(self.grid_host)
        self.grid.setSpacing(18)
        self.grid.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
        self.scroll.setWidget(self.grid_host)
        lay.addWidget(self.scroll, 1)
        self.empty = QLabel(T.BIG_EMPTY)
        self.empty.setObjectName("BigHint")
        self.empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(self.empty)
        self.hint = QLabel(T.BIG_HINT)
        self.hint.setObjectName("BigHint")
        self.hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(self.hint)

        self._clock_timer = QTimer(self)
        self._clock_timer.timeout.connect(self._tick)
        self._clock_timer.start(1000)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        # Tema ne olursa olsun TV modu koyu ve büyük yazılıdır
        self.setStyleSheet("""
            #BigScreen { background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #0d0f17, stop:1 #07080d); }
            #BigScreen QScrollArea, #BigGrid { background: transparent; border: none; }
            #BigTitle { color: #ffffff; font-size: 26pt; font-weight: 700; }
            #BigTab { color: #6b7289; font-size: 17pt; font-weight: 600; padding: 6px 16px; border-radius: 12px; }
            #BigTab[active="true"] { color: #ffffff; background: rgba(139, 92, 246, 0.28); }
            #BigClock { color: #c9cee0; font-size: 22pt; font-weight: 600; }
            #BigHint { color: #6b7289; font-size: 12pt; }
            #BigScreen QScrollBar:vertical { width: 0px; }
        """)

    # ------------------------------------------------------------------ #
    def open(self) -> None:  # noqa: A003
        self.reload()
        self.showFullScreen()
        self.raise_()
        self.activateWindow()
        self.setFocus()

    def _tick(self) -> None:
        self.clock.setText(datetime.now().strftime("%H:%M"))
        for (kind, key), tile in zip(self.entries, self.tiles):
            running = kind == "item" and self.win.ctx.runner.is_running(key)
            if running != tile.running:
                tile.running = running
                tile.update()

    def reload(self) -> None:
        ctx = self.win.ctx
        os_name = ctx.os_name
        items = [i for i in ctx.items if i.profile_for(os_name) is not None]
        usage = {i.id: ctx.history.get(i.id).count for i in items}
        items.sort(key=lambda i: (not i.favorite, -usage.get(i.id, 0), i.name.casefold()))
        name = self.TABS[self.tab]
        if name == "modes":
            self.entries = [("group", g.id) for g in ctx.groups]
        elif name == "games":
            self.entries = [("item", i.id) for i in items if i.category == "Oyun"]
        elif name == "favorites":
            self.entries = [("item", i.id) for i in items if i.favorite]
        else:
            self.entries = [("item", i.id) for i in items]
        for i, lbl in enumerate(self.tab_labels):
            lbl.setProperty("active", "true" if i == self.tab else "false")
            lbl.style().unpolish(lbl)
            lbl.style().polish(lbl)
        while self.grid.count():
            w = self.grid.takeAt(0).widget()
            if w:
                w.deleteLater()
        self.tiles = []
        self._cols = max(1, (self.width() - 120 + 18) // (TILE_W + 18)) if self.width() > 300 else 5
        for n, (kind, key) in enumerate(self.entries):
            if kind == "group":
                g = next(g for g in ctx.groups if g.id == key)
                tile = Tile(g.name, None, g.icon or "▶", T.QUICK_GROUP.format(n=len(g.items)))
            else:
                it = ctx.items_by_id[key]
                pm = item_pixmap(it.icon, self.win._resolve_target(it), 256, os_name)
                emoji = it.icon if it.icon and len(it.icon) <= 3 else CATEGORY_ICONS.get(it.category, "•")
                tile = Tile(it.name, pm, emoji)
            self.tiles.append(tile)
            self.grid.addWidget(tile, n // self._cols, n % self._cols)
        self.empty.setVisible(not self.entries)
        self.index = min(self.index, max(len(self.tiles) - 1, 0))
        self._focus(self.index)
        self._tick()

    def _focus(self, idx: int) -> None:
        if not self.tiles:
            return
        for t in self.tiles:
            if t.focused:
                t.focused = False
                t.update()
        self.index = max(0, min(idx, len(self.tiles) - 1))
        tile = self.tiles[self.index]
        tile.focused = True
        tile.update()
        self.scroll.ensureWidgetVisible(tile, 40, 40)

    # ------------------------------------------------------------------ #
    def handle(self, ev: str) -> None:
        """Klavye ve oyun kolu için ortak eylemler."""
        if ev in ("left", "right", "up", "down"):
            step = {"left": -1, "right": 1, "up": -self._cols, "down": self._cols}[ev]
            self._focus(self.index + step)
        elif ev in ("lb", "rb"):
            self.tab = (self.tab + (1 if ev == "rb" else -1)) % len(self.TABS)
            self.index = 0
            self.reload()
        elif ev == "a" and self.entries:
            kind, key = self.entries[self.index]
            if kind == "group":
                self.win.launch_group(key)
            else:
                self.win.activate_item(key)
        elif ev == "x" and self.entries:
            kind, key = self.entries[self.index]
            if kind == "group":
                self.win.stop_group(key)
            else:
                self.win.request_stop(key)
        elif ev == "y" and self.entries:
            kind, key = self.entries[self.index]
            item = self.win.ctx.items_by_id.get(key) if kind == "item" else None
            if item:
                self.win.toggle_favorite(key, not item.favorite)
                self.reload()
        elif ev in ("b", "start", "back"):
            self.close()

    def keyPressEvent(self, e: QKeyEvent) -> None:  # noqa: N802
        mapping = {Qt.Key.Key_Left: "left", Qt.Key.Key_Right: "right", Qt.Key.Key_Up: "up", Qt.Key.Key_Down: "down",
                   Qt.Key.Key_Return: "a", Qt.Key.Key_Enter: "a", Qt.Key.Key_Space: "a", Qt.Key.Key_Escape: "b",
                   Qt.Key.Key_Backspace: "b", Qt.Key.Key_F11: "b", Qt.Key.Key_Delete: "x", Qt.Key.Key_F: "y",
                   Qt.Key.Key_Tab: "rb", Qt.Key.Key_Backtab: "lb", Qt.Key.Key_PageDown: "rb", Qt.Key.Key_PageUp: "lb"}
        ev = mapping.get(e.key())
        if ev:
            self.handle(ev)
        else:
            super().keyPressEvent(e)

    def resizeEvent(self, e) -> None:  # noqa: N802
        super().resizeEvent(e)
        cols = max(1, (self.width() - 120 + 18) // (TILE_W + 18))
        if cols != self._cols and self.isVisible():
            self.reload()

    def closeEvent(self, e) -> None:  # noqa: N802
        self.closed.emit()
        super().closeEvent(e)
