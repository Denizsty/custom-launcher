"""Çalışan süreçlerin kaynak kullanımı (psutil varsa) ve sunucu sağlık kontrolleri."""

from __future__ import annotations

import socket
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Any

try:
    import psutil  # isteğe bağlı: yoksa kaynak kullanımı gösterilmez
except ImportError:  # pragma: no cover
    psutil = None


# --------------------------------------------------------------------------- #
# Kaynak kullanımı
# --------------------------------------------------------------------------- #
@dataclass
class Usage:
    cpu: float      # yüzde (tüm çekirdekler toplamı / çekirdek sayısı)
    rss: int        # bayt
    procs: int

    def text(self) -> str:
        mb = self.rss / (1024 * 1024)
        mem = f"{mb / 1024:.1f} GB" if mb >= 1024 else f"{mb:.0f} MB"
        return f"CPU {self.cpu:.0f}% · {mem}"


class UsageSampler:
    """psutil.cpu_percent ölçüm arası ister; süreç nesnelerini tikler arasında saklar."""

    def __init__(self) -> None:
        self._procs: dict[int, Any] = {}
        self._ncpu = (psutil.cpu_count() or 1) if psutil else 1

    @property
    def available(self) -> bool:
        return psutil is not None

    def sample(self, pid: int) -> Usage | None:
        if psutil is None:
            return None
        try:
            root = psutil.Process(pid)
            tree = [root, *root.children(recursive=True)]
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            return None
        cpu, rss, alive = 0.0, 0, 0
        for p in tree:
            proc = self._procs.setdefault(p.pid, p)
            try:
                cpu += proc.cpu_percent(None)
                rss += proc.memory_info().rss
                alive += 1
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                self._procs.pop(p.pid, None)
        return Usage(cpu / self._ncpu, rss, alive)

    def forget(self, pids: set[int]) -> None:
        for pid in list(self._procs):
            if pid not in pids:
                self._procs.pop(pid, None)


# --------------------------------------------------------------------------- #
# Sağlık kontrolü
# --------------------------------------------------------------------------- #
def check_health(health: dict[str, Any], timeout: float = 3.0) -> tuple[bool, str]:
    """(sağlıklı mı, açıklama). url varsa HTTP (durum < 500), yoksa TCP portu denenir."""
    url = health.get("url")
    if url:
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "custom-launcher-health"})
            with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310 — kullanıcının kendi adresi
                return resp.status < 500, f"HTTP {resp.status}"
        except urllib.error.HTTPError as exc:
            return exc.code < 500, f"HTTP {exc.code}"
        except (urllib.error.URLError, OSError, ValueError) as exc:
            return False, str(getattr(exc, "reason", exc))
    port = health.get("port")
    if port:
        host = health.get("host") or "127.0.0.1"
        try:
            with socket.create_connection((host, int(port)), timeout=timeout):
                return True, f"TCP {host}:{port}"
        except OSError as exc:
            return False, f"TCP {host}:{port} — {exc.strerror or exc}"
    return True, ""
