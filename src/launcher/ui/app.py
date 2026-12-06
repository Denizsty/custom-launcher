"""Qt uygulamasını başlatır; tek örnek (single instance) olarak çalışır.

Launcher zaten açıksa yeni çalıştırma, mevcut örneğe "show" veya "quick" mesajı gönderip
kapanır. Böylece `custom-launcher --quick` bir sistem kısayoluna atanarak hızlı başlatıcı
anında açılabilir.
"""

from __future__ import annotations

import sys
from pathlib import Path

from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication

from .. import APP_NAME
from .main_window import MainWindow
from .single_instance import InstanceServer, send_to_running
from .theme import apply_theme


def run_gui(root: Path, app_dir: Path, dry_run: bool = False, quick: bool = False) -> int:
    QApplication.setApplicationName(APP_NAME)
    QApplication.setDesktopFileName("custom-launcher")  # Wayland app-id → .desktop eşleşmesi
    app = QApplication.instance() or QApplication(sys.argv)
    if send_to_running("quick" if quick else "show"):
        return 0  # zaten açık; mevcut pencere öne getirildi

    app.setQuitOnLastWindowClosed(False)  # pencere tepsiye küçülünce uygulama kapanmasın
    icon = app_dir / "assets" / "icons" / "app.svg"
    if icon.exists():
        app.setWindowIcon(QIcon(str(icon)))
    win = MainWindow(root, dry_run=dry_run, app_dir=app_dir)
    apply_theme(app, app_dir, win.ctx.settings.theme)
    win._instance_server = InstanceServer(win.handle_instance_message, win)

    if quick:
        win.open_quick()
    else:
        win.show()
    return app.exec()
