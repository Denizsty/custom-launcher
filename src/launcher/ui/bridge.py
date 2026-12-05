"""Süreç motoru callback'lerini (işçi thread'ler) Qt sinyallerine (GUI thread) köprüler."""

from __future__ import annotations

from PySide6.QtCore import QObject, Signal

from ..core.errors import LauncherError
from ..core.models import Status
from ..core.runner import RunnerCallbacks


class RunnerBridge(QObject):
    output = Signal(str, str, str)          # item_id, akış, metin
    status = Signal(str, str, str)          # item_id, Status.value, mesaj
    error = Signal(str, object)             # item_id, LauncherError
    finished = Signal(str, object, float)   # item_id, çıkış kodu, süre
    utility_done = Signal(str, int, str)    # anahtar, çıkış kodu, çıktı

    def callbacks(self) -> RunnerCallbacks:
        # Sinyal emit() thread-güvenlidir; bağlı slotlar GUI thread'inde kuyruğa alınır.
        return RunnerCallbacks(
            on_output=lambda i, s, t: self.output.emit(i, s, t),
            on_status=lambda i, st, m: self.status.emit(i, Status(st).value, m),
            on_error=lambda i, e: self.error.emit(i, e if isinstance(e, LauncherError) else LauncherError(str(e))),
            on_finished=lambda i, rc, rt: self.finished.emit(i, rc, float(rt)),
            on_utility_done=lambda k, rc, t: self.utility_done.emit(k, int(rc), t),
        )
