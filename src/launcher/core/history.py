"""Kullanım geçmişi ve metrikler (data/history.json)."""

from __future__ import annotations

import json
import threading
import time
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path

from ..i18n import _
from .config import atomic_write_json


@dataclass
class ItemStats:
    count: int = 0
    last_run: str | None = None          # ISO zaman damgası
    last_launch_ms: float | None = None  # tıklamadan sürecin başlamasına kadar geçen süre
    total_launch_ms: float = 0.0
    total_runtime_s: float = 0.0
    last_runtime_s: float | None = None
    last_exit_code: int | None = None
    failures: int = 0

    @property
    def avg_launch_ms(self) -> float | None:
        return self.total_launch_ms / self.count if self.count else None

    @property
    def last_run_dt(self) -> datetime | None:
        try:
            return datetime.fromisoformat(self.last_run) if self.last_run else None
        except ValueError:
            return None


class History:
    def __init__(self, path: Path):
        self.path = path
        self._lock = threading.Lock()
        self._stats: dict[str, ItemStats] = {}
        self._daily: dict[str, dict[str, float]] = {}   # "2026-12-06" → {öğe: saniye}
        self.load_warning: str | None = None
        self._load()

    def _load(self) -> None:
        if not self.path.exists():
            return
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            self._daily = {d: {k: float(v) for k, v in items.items()}
                           for d, items in (raw.get("daily") or {}).items() if isinstance(items, dict)}
            fields = ItemStats.__dataclass_fields__
            for key, value in raw.get("items", {}).items():
                self._stats[key] = ItemStats(**{k: v for k, v in value.items() if k in fields})
        except (OSError, ValueError, TypeError, AttributeError) as exc:
            # Bozuk geçmiş dosyası uygulamayı durdurmasın; kenara al ve sıfırdan başla.
            bad = self.path.with_suffix(f".bozuk-{int(time.time())}.json")
            try:
                self.path.rename(bad)
            except OSError:
                pass
            self.load_warning = _("Kullanım geçmişi okunamadı ({e}); {b} olarak saklandı.",
                                  "Usage history could not be read ({e}); saved as {b}.", e=exc, b=bad.name)
            self._stats = {}

    def _save(self) -> None:
        # Günlük kayıtların yalnızca son 90 günü tutulur
        for day in sorted(self._daily)[:-90]:
            self._daily.pop(day, None)
        data = {"version": 1, "items": {k: asdict(v) for k, v in self._stats.items()}, "daily": self._daily}
        try:
            atomic_write_json(self.path, data)
        except OSError:
            pass

    def get(self, item_id: str) -> ItemStats:
        with self._lock:
            return self._stats.get(item_id, ItemStats())

    def record_start(self, item_id: str, launch_ms: float) -> None:
        with self._lock:
            s = self._stats.setdefault(item_id, ItemStats())
            s.count += 1
            s.last_run = datetime.now().isoformat(timespec="seconds")
            s.last_launch_ms = round(launch_ms, 1)
            s.total_launch_ms += launch_ms
            self._save()

    def record_exit(self, item_id: str, exit_code: int | None, runtime_s: float) -> None:
        with self._lock:
            s = self._stats.setdefault(item_id, ItemStats())
            s.last_exit_code = exit_code
            s.last_runtime_s = round(runtime_s, 1)
            s.total_runtime_s += runtime_s
            day = datetime.now().strftime("%Y-%m-%d")
            bucket = self._daily.setdefault(day, {})
            bucket[item_id] = round(bucket.get(item_id, 0.0) + runtime_s, 1)
            if exit_code not in (0, None):
                s.failures += 1
            self._save()

    def record_failure(self, item_id: str) -> None:
        """Süreç hiç başlayamadığında (hazırlık hatası, bulunamayan dosya…)."""
        with self._lock:
            s = self._stats.setdefault(item_id, ItemStats())
            s.failures += 1
            self._save()

    def daily(self, days: int = 14) -> list[tuple[str, dict[str, float]]]:
        """Son `days` gün (eskiden yeniye), boş günler dahil."""
        from datetime import timedelta

        today = datetime.now().date()
        with self._lock:
            return [((today - timedelta(days=n)).isoformat(),
                     dict(self._daily.get((today - timedelta(days=n)).isoformat(), {})))
                    for n in range(days - 1, -1, -1)]

    def all_stats(self) -> dict[str, ItemStats]:
        with self._lock:
            return dict(self._stats)

    def recent(self, limit: int) -> list[str]:
        with self._lock:
            ordered = sorted(
                (k for k, v in self._stats.items() if v.last_run),
                key=lambda k: self._stats[k].last_run or "",
                reverse=True,
            )
        return ordered[:limit]
