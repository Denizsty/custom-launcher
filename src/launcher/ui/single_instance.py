"""Tek örnek (single instance): ikinci çalıştırma mesajını ilk örneğe iletip kapanır.

QtNetwork (QLocalServer) varsa onu kullanır; bazı dağıtımlar PySide6'yı parçalara böldüğü için
QtNetwork yoksa Linux'ta standart kütüphanedeki Unix soketine düşer.
"""

from __future__ import annotations

import getpass
import os
import socket
import tempfile
import threading
from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import QObject, Signal

try:
    from PySide6.QtNetwork import QLocalServer, QLocalSocket
except ImportError:  # ör. Debian'da python3-pyside6.qtnetwork kurulu değil
    QLocalServer = QLocalSocket = None


def _name() -> str:
    try:
        user = getpass.getuser()
    except Exception:  # noqa: BLE001
        user = "user"
    return f"custom-launcher-{user}"


def _unix_path() -> Path:
    base = os.environ.get("XDG_RUNTIME_DIR") or tempfile.gettempdir()
    return Path(base) / f"{_name()}.sock"


def send_to_running(message: str) -> bool:
    """Çalışan bir örnek varsa mesajı iletir ve True döndürür."""
    if QLocalSocket is not None:
        sock = QLocalSocket()
        sock.connectToServer(_name())
        if sock.waitForConnected(300):
            sock.write(message.encode())
            sock.flush()
            sock.waitForBytesWritten(500)
            sock.disconnectFromServer()
            return True
        return False
    if not hasattr(socket, "AF_UNIX"):
        return False
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
            s.settimeout(0.5)
            s.connect(str(_unix_path()))
            s.sendall(message.encode())
        return True
    except OSError:
        return False


class _Relay(QObject):
    received = Signal(str)


class InstanceServer(QObject):
    """İlk örnekte dinler; gelen mesajları GUI thread'inde on_message'a iletir."""

    def __init__(self, on_message: Callable[[str], None], parent: QObject | None = None):
        super().__init__(parent)
        self._relay = _Relay()
        self._relay.received.connect(on_message)
        self._server = None
        if QLocalServer is not None:
            QLocalServer.removeServer(_name())  # önceki çökmeden kalan soket
            self._server = QLocalServer(self)
            if self._server.listen(_name()):
                self._server.newConnection.connect(self._on_qt_connection)
        elif hasattr(socket, "AF_UNIX"):
            path = _unix_path()
            try:
                path.unlink(missing_ok=True)
                srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
                srv.bind(str(path))
                os.chmod(path, 0o600)  # yalnızca bu kullanıcı bağlanabilsin
                srv.listen(4)
                self._server = srv
                threading.Thread(target=self._accept_loop, daemon=True, name="single-instance").start()
            except OSError:
                self._server = None

    def _on_qt_connection(self) -> None:
        conn = self._server.nextPendingConnection()
        if conn is None:
            return
        conn.waitForReadyRead(300)
        self._relay.received.emit(bytes(conn.readAll()).decode(errors="ignore").strip())
        conn.disconnectFromServer()

    def _accept_loop(self) -> None:
        while True:
            try:
                conn, _addr = self._server.accept()
            except OSError:
                return
            with conn:
                conn.settimeout(1)
                try:
                    data = conn.recv(64)
                except OSError:
                    continue
            self._relay.received.emit(data.decode(errors="ignore").strip())
