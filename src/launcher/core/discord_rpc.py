"""Discord Rich Presence: "Oynuyor: <ad>" durumunu yerel Discord istemcisine bildirir.

Ek paket gerekmez. Discord masaüstü uygulamasının yerel IPC kanalı kullanılır:
  Linux / macOS : $XDG_RUNTIME_DIR/discord-ipc-N (ayrıca Flatpak ve Snap yolları)
  Windows       : \\\\.\\pipe\\discord-ipc-N

Çerçeve: <op: uint32 LE><uzunluk: uint32 LE><JSON>. op 0 = el sıkışma, op 1 = komut, op 2 = kapat.
Discord açık değilse sessizce vazgeçer; launcher hiçbir zaman beklemez (işler ayrı thread'de).
Hiçbir veri internete gönderilmez; yalnızca bilgisayardaki Discord uygulamasına yazılır.
"""

from __future__ import annotations

import json
import logging
import os
import queue
import struct
import sys
import tempfile
import threading
import time
import uuid
from pathlib import Path

log = logging.getLogger(__name__)

OP_HANDSHAKE, OP_FRAME, OP_CLOSE = 0, 1, 2


def ipc_paths() -> list[str]:
    if sys.platform.startswith("win"):
        return [rf"\\.\pipe\discord-ipc-{i}" for i in range(10)]
    bases: list[Path] = []
    for var in ("XDG_RUNTIME_DIR", "TMPDIR", "TMP", "TEMP"):
        if os.environ.get(var):
            bases.append(Path(os.environ[var]))
    bases.append(Path(tempfile.gettempdir()))
    out: list[str] = []
    for base in dict.fromkeys(bases):
        for sub in ("", "app/com.discordapp.Discord", "snap.discord", "app/dev.vencord.Vesktop"):
            for i in range(10):
                out.append(str(base / sub / f"discord-ipc-{i}") if sub else str(base / f"discord-ipc-{i}"))
    return out


def encode(op: int, payload: dict) -> bytes:
    data = json.dumps(payload, separators=(",", ":")).encode("utf-8")
    return struct.pack("<II", op, len(data)) + data


def activity_payload(name: str, started: float | None, pid: int | None = None) -> dict:
    """SET_ACTIVITY komutu. name boşsa durum temizlenir."""
    activity = None
    if name:
        activity = {"details": name[:128], "timestamps": {"start": int(started or time.time())},
                    "assets": {"large_text": "Custom Launcher"}}
    return {"cmd": "SET_ACTIVITY", "args": {"pid": pid or os.getpid(), "activity": activity},
            "nonce": uuid.uuid4().hex}


class _Conn:
    def __init__(self, path: str):
        self.path = path
        if sys.platform.startswith("win"):
            self._f = open(path, "r+b", buffering=0)  # noqa: SIM115 — named pipe
            self._sock = None
        else:
            import socket

            self._sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            self._sock.settimeout(3)
            self._sock.connect(path)
            self._f = None

    def send(self, op: int, payload: dict) -> None:
        data = encode(op, payload)
        if self._sock is not None:
            self._sock.sendall(data)
        else:
            self._f.write(data)

    def recv(self) -> tuple[int, dict]:
        head = self._read(8)
        op, length = struct.unpack("<II", head)
        return op, json.loads(self._read(length).decode("utf-8") or "{}")

    def _read(self, n: int) -> bytes:
        buf = b""
        while len(buf) < n:
            chunk = self._sock.recv(n - len(buf)) if self._sock is not None else self._f.read(n - len(buf))
            if not chunk:
                raise ConnectionError("Discord bağlantısı kapandı")
            buf += chunk
        return buf

    def close(self) -> None:
        try:
            if self._sock is not None:
                self._sock.close()
            elif self._f is not None:
                self._f.close()
        except OSError:
            pass


class DiscordPresence:
    """set(ad) / clear() çağrıları kuyruğa alınır; arka planda tek thread uygular."""

    def __init__(self, client_id: str):
        self.client_id = client_id
        self._q: queue.Queue[tuple[str, float | None] | None] = queue.Queue()
        self._conn: _Conn | None = None
        self._thread = threading.Thread(target=self._run, daemon=True, name="discord-rpc")
        self._thread.start()

    def set(self, name: str, started: float | None = None) -> None:
        self._q.put((name, started))

    def clear(self) -> None:
        self._q.put(("", None))

    def close(self) -> None:
        self._q.put(None)

    # ------------------------------------------------------------------ #
    def _connect(self) -> bool:
        for path in ipc_paths():
            if not sys.platform.startswith("win") and not os.path.exists(path):
                continue
            try:
                conn = _Conn(path)
                conn.send(OP_HANDSHAKE, {"v": 1, "client_id": self.client_id})
                op, data = conn.recv()
                if op == OP_FRAME and data.get("evt") == "READY":
                    self._conn = conn
                    return True
                log.info("Discord el sıkışması reddedildi: %s", data.get("message", data))
                conn.close()
                return False  # kimlik geçersiz; diğer kanalları denemek anlamsız
            except OSError:
                continue
        return False

    def _run(self) -> None:
        while True:
            msg = self._q.get()
            while not self._q.empty():  # yalnızca en son durumu uygula
                nxt = self._q.get()
                if nxt is None:
                    msg = None
                    break
                msg = nxt
            if msg is None:
                if self._conn:
                    try:
                        self._conn.send(OP_CLOSE, {})
                    except OSError:
                        pass
                    self._conn.close()
                return
            name, started = msg
            for _attempt in range(2):
                if self._conn is None and not self._connect():
                    break
                try:
                    self._conn.send(OP_FRAME, activity_payload(name, started))
                    self._conn.recv()
                    break
                except (OSError, ValueError, ConnectionError):
                    if self._conn:
                        self._conn.close()
                    self._conn = None  # Discord yeniden başlatılmış olabilir; bir kez daha dene
