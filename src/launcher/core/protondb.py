"""ProtonDB uyumluluk puanı (#49): Linux'ta Steam oyunlarının Proton ile ne kadar iyi çalıştığı.

Yalnızca Steam uygulama numarası gönderilir; sonuçlar 7 gün önbellekte tutulur.
"""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.request
from pathlib import Path

from .. import __version__

URL = "https://www.protondb.com/api/v1/reports/summaries/{appid}.json"
TTL = 7 * 24 * 3600
TIERS = ("platinum", "gold", "silver", "bronze", "borked", "pending")


class ProtonDBCache:
    def __init__(self, path: Path):
        self.path = path
        try:
            self._data: dict[str, list] = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            self._data = {}

    def get(self, appid: str) -> str | None:
        entry = self._data.get(appid)
        if entry and time.time() - entry[1] < TTL:
            return entry[0]
        return None

    def fetch(self, appid: str, timeout: float = 8) -> str | None:
        """Ağdan çeker (önbellekte yoksa). 'unknown' = ProtonDB'de kayıt yok."""
        cached = self.get(appid)
        if cached:
            return cached
        req = urllib.request.Request(URL.format(appid=appid), headers={"User-Agent": f"custom-launcher/{__version__}"})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310 — sabit https adresi
                tier = (json.loads(resp.read().decode()).get("tier") or "unknown").lower()
        except urllib.error.HTTPError as exc:
            tier = "unknown" if exc.code == 404 else None
        except (urllib.error.URLError, TimeoutError, OSError, ValueError):
            tier = None
        if tier:
            self._data[appid] = [tier, time.time()]
            try:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                self.path.write_text(json.dumps(self._data), encoding="utf-8")
            except OSError:
                pass
        return tier
