"""Qt uygulamasını başlatır."""

from __future__ import annotations

import sys
from pathlib import Path

from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication

from .. import APP_NAME
from .main_window import MainWindow
from .theme import apply_dark_theme


def run_gui(root: Path, app_dir: Path, dry_run: bool = False) -> int:
    QApplication.setApplicationName(APP_NAME)
    QApplication.setDesktopFileName("custom-launcher")  # Wayland app-id → .desktop eşleşmesi
    app = QApplication.instance() or QApplication(sys.argv)
    apply_dark_theme(app, app_dir)
    icon = app_dir / "assets" / "icons" / "app.svg"
    if icon.exists():
        app.setWindowIcon(QIcon(str(icon)))
    win = MainWindow(root, dry_run=dry_run, app_dir=app_dir)
    win.show()
    return app.exec()
