"""Hazır kart şablonları: assets/templates/*.json ve <kök>/templates/*.json.

Şablon biçimi:
{
  "name": {"tr": "...", "en": "..."},
  "description": {"tr": "...", "en": "..."},
  "params": [{"key": "port", "label": {"tr": "Port", "en": "Port"}, "default": "8000"}],
  "item": { ... apps.json öğesi; metinlerde {{port}} gibi yer tutucular ... }
}
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from ..i18n import get_language

_PLACEHOLDER = re.compile(r"\{\{\s*([a-z0-9_]+)\s*\}\}")


def _text(value: Any) -> str:
    if isinstance(value, dict):
        lang = get_language()
        return str(value.get(lang) or value.get("en") or value.get("tr") or "")
    return str(value or "")


@dataclass
class Param:
    key: str
    label: str
    default: str = ""


@dataclass
class Template:
    id: str
    name: str
    description: str
    item: dict[str, Any]
    params: list[Param] = field(default_factory=list)

    def render(self, values: dict[str, str]) -> dict[str, Any]:
        merged = {p.key: p.default for p in self.params}
        merged.update({k: v for k, v in values.items() if v is not None})

        def sub(obj: Any) -> Any:
            if isinstance(obj, str):
                return _PLACEHOLDER.sub(lambda m: str(merged.get(m.group(1), m.group(0))), obj)
            if isinstance(obj, list):
                return [sub(x) for x in obj]
            if isinstance(obj, dict):
                return {k: sub(v) for k, v in obj.items()}
            return obj

        item = sub(json.loads(json.dumps(self.item)))
        item["id"] = slug(str(item.get("id") or self.id))
        return item


def slug(text: str) -> str:
    """apps.json kimlik kuralına uydur: küçük harf, rakam, '-' ve '_'."""
    s = text.casefold().translate(str.maketrans("çğıöşü", "cgiosu"))
    s = re.sub(r"[^a-z0-9_-]+", "-", s).strip("-_")
    return s or "oge"


def load_templates(*dirs: Path) -> list[Template]:
    out: dict[str, Template] = {}
    for d in dirs:
        if not d or not d.is_dir():
            continue
        for path in sorted(d.glob("*.json")):
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
                params = [Param(str(p["key"]), _text(p.get("label")) or str(p["key"]), str(p.get("default", "")))
                          for p in data.get("params", [])]
                out[path.stem] = Template(path.stem, _text(data.get("name")) or path.stem,
                                          _text(data.get("description")), dict(data["item"]), params)
            except (OSError, ValueError, KeyError, TypeError):
                continue  # bozuk şablonu atla
    return sorted(out.values(), key=lambda t: t.name.casefold())
