"""Oyun kolu okuyucu (Qt'siz): soyut tuş olayları üretir.

Linux  : /dev/input/js* (eski joystick arayüzü; çekirdekle gelir, ek paket gerekmez)
Windows: XInput (xinput1_4.dll / xinput9_1_0.dll) — Xbox uyumlu kollar

Olaylar: "up", "down", "left", "right", "a", "b", "x", "y", "start", "back", "lb", "rb".
Analog çubuk / D-pad basılı tutulunca olay tekrarlanır (menüde kaydırma için).
"""

from __future__ import annotations

import glob
import os
import struct
import sys
import threading
import time
from collections.abc import Callable

Event = str
_REPEAT_DELAY = 0.40
_REPEAT_RATE = 0.12
_DEADZONE = 0.55

# Linux js arayüzü: Xbox / xpad sürücüsü düzeni (çoğu kol bu düzene uyar)
_JS_BUTTONS = {0: "a", 1: "b", 2: "x", 3: "y", 4: "lb", 5: "rb", 6: "back", 7: "start", 8: "start"}
_JS_EVENT = struct.Struct("<IhBB")  # zaman, değer, tür, numara
_JS_BUTTON, _JS_AXIS, _JS_INIT = 0x01, 0x02, 0x80


class GamepadReader:
    """Arka plan thread'inde kolu okur; on_event(olay) çağırır (Qt'de sinyale bağlanır)."""

    def __init__(self, on_event: Callable[[Event], None]):
        self.on_event = on_event
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self.connected = False

    def start(self) -> None:
        if self._thread is None:
            self._thread = threading.Thread(target=self._run, daemon=True, name="gamepad")
            self._thread.start()

    def stop(self) -> None:
        self._stop.set()

    # ------------------------------------------------------------------ #
    def _run(self) -> None:
        while not self._stop.is_set():
            try:
                if sys.platform.startswith("win"):
                    self._run_xinput()
                else:
                    self._run_linux()
            except Exception:  # noqa: BLE001 — kol çıkarılırsa bir süre sonra yeniden dene
                self.connected = False
            self._stop.wait(2.0)

    # --- Linux ---------------------------------------------------------- #
    def _run_linux(self) -> None:
        devices = sorted(glob.glob("/dev/input/js*"))
        if not devices:
            self.connected = False
            return
        fd = os.open(devices[0], os.O_RDONLY | os.O_NONBLOCK)
        self.connected = True
        held: dict[str, float] = {}       # yön → bir sonraki tekrar zamanı
        axes: dict[int, float] = {}
        try:
            while not self._stop.is_set():
                try:
                    data = os.read(fd, _JS_EVENT.size * 32)
                except BlockingIOError:
                    data = b""
                for off in range(0, len(data) - _JS_EVENT.size + 1, _JS_EVENT.size):
                    _t, value, etype, number = _JS_EVENT.unpack_from(data, off)
                    if etype & _JS_INIT:
                        continue
                    if etype & _JS_BUTTON and value == 1 and number in _JS_BUTTONS:
                        self.on_event(_JS_BUTTONS[number])
                    elif etype & _JS_AXIS:
                        axes[number] = value / 32767.0
                self._directions(_axes_to_dirs(axes), held)
                time.sleep(0.016)
        finally:
            os.close(fd)

    # --- Windows -------------------------------------------------------- #
    def _run_xinput(self) -> None:
        import ctypes

        class _Pad(ctypes.Structure):
            _fields_ = [("buttons", ctypes.c_ushort), ("lt", ctypes.c_ubyte), ("rt", ctypes.c_ubyte),
                        ("lx", ctypes.c_short), ("ly", ctypes.c_short), ("rx", ctypes.c_short), ("ry", ctypes.c_short)]

        class _State(ctypes.Structure):
            _fields_ = [("packet", ctypes.c_uint), ("pad", _Pad)]

        dll = None
        for name in ("xinput1_4", "xinput1_3", "xinput9_1_0"):
            try:
                dll = ctypes.WinDLL(name)
                break
            except OSError:
                continue
        if dll is None:
            return
        bits = {0x1000: "a", 0x2000: "b", 0x4000: "x", 0x8000: "y", 0x0010: "start", 0x0020: "back",
                0x0100: "lb", 0x0200: "rb"}
        dpad = {0x0001: "up", 0x0002: "down", 0x0004: "left", 0x0008: "right"}
        prev = 0
        held: dict[str, float] = {}
        state = _State()
        while not self._stop.is_set():
            if dll.XInputGetState(0, ctypes.byref(state)) != 0:  # kol bağlı değil
                self.connected = False
                return
            self.connected = True
            b = state.pad.buttons
            for bit, name in bits.items():
                if b & bit and not prev & bit:
                    self.on_event(name)
            prev = b
            dirs = {name for bit, name in dpad.items() if b & bit}
            dirs |= _axes_to_dirs({0: state.pad.lx / 32767.0, 1: -state.pad.ly / 32767.0})
            self._directions(dirs, held)
            time.sleep(0.016)

    # ------------------------------------------------------------------ #
    def _directions(self, active: set[str], held: dict[str, float]) -> None:
        now = time.monotonic()
        for d in list(held):
            if d not in active:
                held.pop(d)
        for d in active:
            due = held.get(d)
            if due is None:
                self.on_event(d)
                held[d] = now + _REPEAT_DELAY
            elif now >= due:
                self.on_event(d)
                held[d] = now + _REPEAT_RATE


def _axes_to_dirs(axes: dict[int, float]) -> set[str]:
    """Sol çubuk (0, 1) ve D-pad şapkası (6, 7) → yönler. Y ekseni aşağı pozitif."""
    out: set[str] = set()
    for x_axis, y_axis in ((0, 1), (6, 7)):
        x, y = axes.get(x_axis, 0.0), axes.get(y_axis, 0.0)
        if x <= -_DEADZONE:
            out.add("left")
        elif x >= _DEADZONE:
            out.add("right")
        if y <= -_DEADZONE:
            out.add("up")
        elif y >= _DEADZONE:
            out.add("down")
    return out
