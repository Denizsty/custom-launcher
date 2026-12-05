"""Testler için ortak yardımcılar: geçici proje kökü oluşturur."""

from __future__ import annotations

import json
import logging
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

# Testlerde beklenen hata logları çıktıyı kirletmesin.
logging.getLogger("launcher").addHandler(logging.NullHandler())
logging.getLogger("launcher").propagate = False


def make_root(items: list | None = None, settings: dict | None = None, raw_apps: str | None = None) -> Path:
    root = Path(tempfile.mkdtemp(prefix="launcher-test-"))
    (root / "config").mkdir()
    (root / "data").mkdir()
    if raw_apps is not None:
        (root / "config" / "apps.json").write_text(raw_apps, encoding="utf-8")
    elif items is not None:
        (root / "config" / "apps.json").write_text(json.dumps({"version": 1, "items": items}), encoding="utf-8")
    (root / "config" / "settings.json").write_text(json.dumps(settings or {"drives": {}}), encoding="utf-8")
    return root


def item(id_: str = "ornek", **profile) -> dict:
    prof = {"type": "command", "target": "echo merhaba"}
    prof.update(profile)
    return {"id": id_, "name": id_.title(), "category": "Script", "profiles": {"linux": prof, "windows": prof}}
