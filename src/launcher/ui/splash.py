"""Açılış animasyonu: logo büyüyerek belirir, halka döner, pencere hazır olunca solarak kapanır.

Pencere saydamlığı Wayland'da her bileşik yöneticide desteklenmediği için solma efekti
pencerenin opaklığıyla değil, çizim sırasında alfa ile yapılır.
"""

from __future__ import annotations

import math
from collections.abc import Callable

from PySide6.QtCore import QEasingCurve, QElapsedTimer, QPointF, QRectF, Qt, QTimer, QVariantAnimation
from PySide6.QtGui import QColor, QFont, QIcon, QLinearGradient, QPainter, QPainterPath, QPen, QRadialGradient
from PySide6.QtWidgets import QApplication, QWidget

from .. import __version__
from .. import strings as T

MIN_VISIBLE_MS = 900  # çok hızlı açılışlarda bile animasyon yarım kalmasın


class SplashScreen(QWidget):
    def __init__(self, logo_path: str | None, dark: bool = True):
        super().__init__(None, Qt.WindowType.FramelessWindowHint | Qt.WindowType.SplashScreen
                         | Qt.WindowType.WindowStaysOnTopHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.setFixedSize(420, 300)
        self._logo = QIcon(logo_path).pixmap(160, 160) if logo_path else None
        self._dark = dark
        self._intro = 0.0     # 0 → 1: giriş animasyonu
        self._alpha = 1.0     # 1 → 0: çıkış solması
        self._angle = 0.0
        self._status = T.SPLASH_LOADING
        self._clock = QElapsedTimer()

        self._intro_anim = QVariantAnimation(self, startValue=0.0, endValue=1.0, duration=650)
        self._intro_anim.setEasingCurve(QEasingCurve.Type.OutBack)
        self._intro_anim.valueChanged.connect(self._set_intro)
        self._spin = QTimer(self)
        self._spin.timeout.connect(self._tick)

    # ------------------------------------------------------------------ #
    def start(self) -> None:
        screen = QApplication.primaryScreen()
        if screen is not None:
            geo = screen.availableGeometry()
            self.move(geo.center().x() - self.width() // 2, geo.center().y() - self.height() // 2)
        self._clock.start()
        self.show()
        self._intro_anim.start()
        self._spin.start(16)
        QApplication.processEvents()

    def set_status(self, text: str) -> None:
        self._status = text
        self.update()
        QApplication.processEvents()

    def finish(self, on_done: Callable[[], None]) -> None:
        """En kısa görünme süresi dolunca solarak kapanır, ardından on_done çağrılır."""
        remaining = max(0, MIN_VISIBLE_MS - self._clock.elapsed())

        def fade() -> None:
            anim = QVariantAnimation(self, startValue=1.0, endValue=0.0, duration=260)
            anim.setEasingCurve(QEasingCurve.Type.InCubic)
            anim.valueChanged.connect(self._set_alpha)

            def done() -> None:
                self._spin.stop()
                self.close()
                on_done()

            anim.finished.connect(done)
            anim.start()

        QTimer.singleShot(remaining, fade)

    # ------------------------------------------------------------------ #
    def _set_intro(self, v) -> None:
        self._intro = float(v)
        self.update()

    def _set_alpha(self, v) -> None:
        self._alpha = float(v)
        self.update()

    def _tick(self) -> None:
        self._angle = (self._angle + 4.5) % 360
        self.update()

    def paintEvent(self, _event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setOpacity(self._alpha * min(1.0, self._intro * 1.6))
        w, h = self.width(), self.height()

        # Arka plan paneli
        panel = QRectF(10, 10, w - 20, h - 20)
        path = QPainterPath()
        path.addRoundedRect(panel, 22, 22)
        bg = QLinearGradient(panel.topLeft(), panel.bottomRight())
        if self._dark:
            bg.setColorAt(0, QColor("#141726"))
            bg.setColorAt(1, QColor("#1b1335"))
            border, title_color, sub_color = QColor(139, 92, 246, 110), QColor("#ffffff"), QColor("#8b93a7")
        else:
            bg.setColorAt(0, QColor("#ffffff"))
            bg.setColorAt(1, QColor("#efeafd"))
            border, title_color, sub_color = QColor(139, 92, 246, 90), QColor("#111827"), QColor("#6b7280")
        p.fillPath(path, bg)
        p.setPen(QPen(border, 1.2))
        p.drawPath(path)

        cx, cy = w / 2, 118
        # Parıltı
        glow = QRadialGradient(QPointF(cx, cy), 95)
        glow.setColorAt(0, QColor(139, 92, 246, int(90 * self._intro)))
        glow.setColorAt(1, QColor(139, 92, 246, 0))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(glow)
        p.drawEllipse(QPointF(cx, cy), 95, 95)

        # Dönen halka (iki renkli yay)
        ring = QRectF(cx - 62, cy - 62, 124, 124)
        for offset, color in ((0, QColor("#6366f1")), (180, QColor("#a78bfa"))):
            pen = QPen(color, 4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
            p.setPen(pen)
            p.drawArc(ring, int(-(self._angle + offset) * 16), int(100 * 16))

        # Logo (OutBack ile hafif taşarak büyür)
        if self._logo is not None:
            size = 92 * max(0.0, self._intro)
            p.drawPixmap(QRectF(cx - size / 2, cy - size / 2, size, size), self._logo, QRectF(self._logo.rect()))

        # Başlık ve durum
        title_font = QFont(self.font())
        title_font.setPointSizeF(17)
        title_font.setBold(True)
        p.setFont(title_font)
        p.setPen(title_color)
        rise = (1 - min(1.0, self._intro)) * 14
        p.drawText(QRectF(0, 196 + rise, w, 30), Qt.AlignmentFlag.AlignCenter, "Custom Launcher")
        small = QFont(self.font())
        small.setPointSizeF(9)
        p.setFont(small)
        p.setPen(sub_color)
        dots = "." * (1 + int(self._angle / 40) % 3)
        p.drawText(QRectF(0, 228 + rise, w, 20), Qt.AlignmentFlag.AlignCenter, f"{self._status.rstrip('.…')}{dots}")
        p.drawText(QRectF(0, h - 40, w - 28, 16), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, f"v{__version__}")
        p.end()


def ease_out(t: float) -> float:
    return 1 - math.pow(1 - t, 3)
