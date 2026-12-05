"""apps.json / settings.json şemaları ve bağımlılıksız mini doğrulayıcı.

jsonschema paketine bağımlı olmamak ve hata mesajlarını tamamen Türkçe
üretebilmek için JSON Schema'nın burada kullanılan alt kümesini kendimiz
uyguluyoruz: type, enum, required, properties, patternProperties,
additionalProperties, items, minLength, pattern, minProperties,
minimum, exclusiveMinimum.

'_' ile başlayan anahtarlar her nesnede serbesttir (yorum/not için).
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from .models import CATEGORIES, OS_OVERRIDES, PROFILE_TYPES

_COMMENT = {"^_": {}}  # "_not": "..." gibi yorum alanlarına izin ver

_STR_LIST = {"type": "array", "items": {"type": "string", "minLength": 1}}
_OPT_STR = {"type": ["string", "null"]}

PROFILE_SCHEMA: dict[str, Any] = {
    "type": "object",
    "required": ["type", "target"],
    "additionalProperties": False,
    "patternProperties": _COMMENT,
    "properties": {
        "type": {"enum": list(PROFILE_TYPES)},
        "target": {"type": "string", "minLength": 1},
        "args": {"type": "array", "items": {"type": "string"}},
        "working_dir": _OPT_STR,
        "env": {"type": "object", "additionalProperties": {"type": "string"}},
        "pre_commands": _STR_LIST,
        "post_commands": _STR_LIST,
        "require_mount": _OPT_STR,
        "check_path": _OPT_STR,
        "interpreter": _OPT_STR,
        "timeout": {"type": ["number", "null"], "exclusiveMinimum": 0},
    },
}

ITEM_SCHEMA: dict[str, Any] = {
    "type": "object",
    "required": ["id", "name", "category", "profiles"],
    "additionalProperties": False,
    "patternProperties": _COMMENT,
    "properties": {
        "id": {"type": "string", "pattern": r"^[a-z0-9][a-z0-9_-]*$"},
        "name": {"type": "string", "minLength": 1},
        "description": {"type": "string"},
        "category": {"enum": list(CATEGORIES)},
        "tags": {"type": "array", "items": {"type": "string", "minLength": 1}},
        "favorite": {"type": "boolean"},
        "os_override": {"enum": list(OS_OVERRIDES)},
        "icon": _OPT_STR,
        "profiles": {
            "type": "object",
            "minProperties": 1,
            "additionalProperties": False,
            "patternProperties": _COMMENT,
            "properties": {"linux": PROFILE_SCHEMA, "windows": PROFILE_SCHEMA},
        },
    },
}

APPS_ROOT_SCHEMA: dict[str, Any] = {
    "type": "object",
    "required": ["items"],
    "additionalProperties": False,
    "patternProperties": _COMMENT,
    "properties": {
        "version": {"type": "integer", "minimum": 1},
        "items": {"type": "array"},  # öğeler tek tek ITEM_SCHEMA ile doğrulanır
    },
}

DRIVE_SCHEMA: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "patternProperties": _COMMENT,
    "properties": {
        "label": {"type": "string"},
        "linux": _OPT_STR,
        "windows": _OPT_STR,
        "device": _OPT_STR,
    },
}

SETTINGS_SCHEMA: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "patternProperties": _COMMENT,
    "properties": {
        "drives": {
            "type": "object",
            "patternProperties": {"^_": {}, r"^[A-Za-z][A-Za-z0-9_]*$": DRIVE_SCHEMA},
            "additionalProperties": False,
        },
        "command_timeout": {"type": "number", "exclusiveMinimum": 0},
        "stop_grace_seconds": {"type": "number", "minimum": 0},
        "confirm_dangerous": {"type": "boolean"},
        "dry_run": {"type": "boolean"},
        "recent_limit": {"type": "integer", "minimum": 0},
        "editor": {"type": "string"},
        "log_max_lines": {"type": "integer", "minimum": 100},
        "status_refresh_seconds": {"type": "number", "minimum": 1},
        "shell_linux": {"type": "string", "minLength": 1},
        "hide_unsupported": {"type": "boolean"},
    },
}


@dataclass
class SchemaError:
    path: str
    message: str

    def __str__(self) -> str:
        return f"{self.path or '(kök)'}: {self.message}"


_TYPE_NAMES = {
    "object": "nesne ({…})",
    "array": "liste ([…])",
    "string": "metin",
    "boolean": "true/false",
    "integer": "tam sayı",
    "number": "sayı",
    "null": "null",
}


def _type_ok(value: Any, t: str) -> bool:
    if t == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    if t == "number":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    if t == "boolean":
        return isinstance(value, bool)
    return isinstance(
        value, {"object": dict, "array": list, "string": str, "null": type(None)}[t]
    )


def _type_of(value: Any) -> str:
    for t in ("boolean", "integer", "number", "string", "array", "object", "null"):
        if _type_ok(value, t):
            return _TYPE_NAMES[t]
    return type(value).__name__


def _join(path: str, key: str | int) -> str:
    if isinstance(key, int):
        return f"{path}[{key}]"
    return f"{path}.{key}" if path else key


def validate(value: Any, schema: dict[str, Any], path: str = "") -> list[SchemaError]:
    """Değeri şemaya göre doğrular, Türkçe hata listesi döndürür."""
    errors: list[SchemaError] = []

    if "type" in schema:
        types = schema["type"] if isinstance(schema["type"], list) else [schema["type"]]
        if not any(_type_ok(value, t) for t in types):
            expected = " veya ".join(_TYPE_NAMES[t] for t in types)
            return [SchemaError(path, f"tür hatalı: {expected} bekleniyordu, {_type_of(value)} bulundu")]

    if "enum" in schema and value not in schema["enum"]:
        allowed = ", ".join(repr(v) for v in schema["enum"])
        errors.append(SchemaError(path, f"geçersiz değer {value!r}; izin verilenler: {allowed}"))

    if isinstance(value, str):
        if len(value) < schema.get("minLength", 0):
            errors.append(SchemaError(path, "boş bırakılamaz"))
        if "pattern" in schema and not re.search(schema["pattern"], value):
            errors.append(
                SchemaError(
                    path,
                    f"biçim hatalı: {value!r} (yalnızca küçük harf, rakam, '-' ve '_' kullanılabilir)",
                )
            )

    if _type_ok(value, "number"):
        if "minimum" in schema and value < schema["minimum"]:
            errors.append(SchemaError(path, f"en az {schema['minimum']} olmalı"))
        if "exclusiveMinimum" in schema and value <= schema["exclusiveMinimum"]:
            errors.append(SchemaError(path, f"{schema['exclusiveMinimum']} değerinden büyük olmalı"))

    if isinstance(value, dict):
        for key in schema.get("required", []):
            if key not in value:
                errors.append(SchemaError(path, f"'{key}' alanı zorunlu ama eksik"))
        props = schema.get("properties", {})
        patterns = schema.get("patternProperties", {})
        additional = schema.get("additionalProperties", True)
        unknown: list[str] = []
        for key, sub in value.items():
            sub_path = _join(path, key)
            if key in props:
                errors.extend(validate(sub, props[key], sub_path))
                continue
            matched = [s for pat, s in patterns.items() if re.search(pat, key)]
            if matched:
                for s in matched:
                    errors.extend(validate(sub, s, sub_path))
            elif additional is False:
                unknown.append(key)
            elif isinstance(additional, dict):
                errors.extend(validate(sub, additional, sub_path))
        if unknown:
            known = ", ".join(props) if props else "-"
            errors.append(
                SchemaError(
                    path,
                    f"bilinmeyen alan(lar): {', '.join(unknown)} (yazım hatası olabilir; geçerli alanlar: {known})",
                )
            )
        if len([k for k in value if not k.startswith("_")]) < schema.get("minProperties", 0):
            errors.append(SchemaError(path, "en az bir profil (linux veya windows) tanımlanmalı"))

    if isinstance(value, list) and "items" in schema:
        for i, sub in enumerate(value):
            errors.extend(validate(sub, schema["items"], _join(path, i)))

    return errors
