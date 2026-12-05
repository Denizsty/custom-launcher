"""apps.json / settings.json yükleme, doğrulama, yedekleme ve güvenli yazma.

Dayanıklılık stratejisi:
  1. apps.json okunur ve doğrulanır. Tamamen geçerliyse apps.json.bak
     ("son sağlam sürüm") güncellenir.
  2. JSON bozuk veya kök yapı hatalıysa apps.json.bak kullanılır.
  3. Yedek de yoksa/bozuksa apps.example.json kullanılır.
  4. Yedekten/örnekten yüklendiğinde yapılandırma SALT-OKUNUR kabul edilir;
     böylece kullanıcının bozuk dosyası üzerine yazılıp emeği kaybolmaz.
  5. Tek tek hatalı öğeler atlanır, geri kalanlar yüklenir.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import tempfile
import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .errors import ConfigError
from .models import AppItem, Settings
from .schema import APPS_ROOT_SCHEMA, ITEM_SCHEMA, SETTINGS_SCHEMA, validate

DEFAULT_SETTINGS: dict[str, Any] = {
    "drives": {},
    "command_timeout": 60,
    "stop_grace_seconds": 5,
    "confirm_dangerous": True,
    "dry_run": False,
    "recent_limit": 8,
    "editor": "",
    "log_max_lines": 5000,
    "status_refresh_seconds": 5,
    "shell_linux": "/bin/bash",
    "hide_unsupported": True,
}

# json modülünün İngilizce hata mesajlarının Türkçe karşılıkları
_JSON_MSG_TR = {
    "Expecting ',' delimiter": "virgül (',') eksik",
    "Expecting ':' delimiter": "iki nokta (':') eksik",
    "Expecting property name enclosed in double quotes": (
        "alan adı çift tırnak içinde olmalı (son öğeden sonra fazladan virgül olabilir)"
    ),
    "Expecting value": "değer bekleniyordu (boş dosya veya fazladan virgül olabilir)",
    "Extra data": "dosya sonunda fazladan veri var",
    "Unterminated string starting at": "kapanmamış metin (tırnak eksik)",
    "Invalid control character at": "metin içinde geçersiz karakter",
    "Invalid \\escape": (
        "geçersiz kaçış karakteri — Windows yollarında '\\' yerine '/' veya '\\\\' kullanın"
    ),
    "Invalid \\uXXXX escape": "geçersiz \\u kaçış dizisi",
}


def _tr_json_error(exc: json.JSONDecodeError) -> str:
    msg = exc.msg
    for en, tr in _JSON_MSG_TR.items():
        if msg.startswith(en):
            msg = tr
            break
    return f"satır {exc.lineno}, sütun {exc.colno}: {msg}"


@dataclass
class LoadResult:
    items: list[AppItem] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    source: str = "primary"  # primary | backup | example | empty
    read_only: bool = False


def atomic_write_json(path: Path, data: Any) -> None:
    """JSON'u önce geçici dosyaya yazar, sonra atomik olarak yerine taşır."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
            json.dump(data, fh, ensure_ascii=False, indent=2)
            fh.write("\n")
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


class ConfigManager:
    def __init__(self, root: Path, example_path: Path | None = None):
        self.root = root
        self.config_dir = root / "config"
        self.apps_path = self.config_dir / "apps.json"
        self.backup_path = self.config_dir / "apps.json.bak"
        self.example_path = example_path or self.config_dir / "apps.example.json"
        self.settings_path = self.config_dir / "settings.json"
        self._raw_apps: dict[str, Any] | None = None
        self._read_only = False
        self._lock = threading.Lock()

    # ------------------------------------------------------------------ #
    # apps.json
    # ------------------------------------------------------------------ #
    def _read_json(self, path: Path) -> tuple[Any | None, str | None]:
        try:
            text = path.read_text(encoding="utf-8-sig")
        except FileNotFoundError:
            return None, f"{path.name} bulunamadı"
        except OSError as exc:
            return None, f"{path.name} okunamadı: {exc.strerror or exc}"
        if not text.strip():
            return None, f"{path.name} boş"
        try:
            return json.loads(text), None
        except json.JSONDecodeError as exc:
            return None, f"{path.name} geçerli JSON değil — {_tr_json_error(exc)}"

    def _root_errors(self, data: Any, name: str) -> list[str]:
        return [f"{name}: {e}" for e in validate(data, APPS_ROOT_SCHEMA)]

    def load_apps(self) -> LoadResult:
        with self._lock:
            return self._load_apps_locked()

    def _load_apps_locked(self) -> LoadResult:
        result = LoadResult()

        if not self.apps_path.exists() and self.example_path.exists():
            shutil.copy2(self.example_path, self.apps_path)
            result.warnings.append(
                "config/apps.json bulunamadı; örnek yapılandırmadan (apps.example.json) yeni bir dosya oluşturuldu."
            )

        data, err = self._read_json(self.apps_path)
        if err is None:
            root_errs = self._root_errors(data, "apps.json")
            if root_errs:
                err = "; ".join(root_errs)

        if err is not None:
            result.errors.append(f"Yapılandırma hatası: {err}")
            for source, path in (("backup", self.backup_path), ("example", self.example_path)):
                fb, fb_err = self._read_json(path)
                if fb_err is None and not self._root_errors(fb, path.name):
                    data = fb
                    result.source = source
                    break
            else:
                data = {"items": []}
                result.source = "empty"
            result.read_only = True
            label = {
                "backup": "son sağlam yedek (apps.json.bak)",
                "example": "örnek yapılandırma (apps.example.json)",
                "empty": "boş yapılandırma",
            }[result.source]
            result.warnings.append(
                f"Geçici olarak {label} kullanılıyor. apps.json düzeltilene kadar "
                "değişiklikler (favori vb.) kaydedilmeyecek."
            )

        items, item_errors = self._parse_items(data)
        result.items = items
        result.errors.extend(item_errors)

        self._raw_apps = data
        self._read_only = result.read_only

        # Hiç hata yoksa "son sağlam sürüm" yedeğini güncelle.
        if result.source == "primary" and not result.errors:
            self._update_backup()
        return result

    def _parse_items(self, data: dict[str, Any]) -> tuple[list[AppItem], list[str]]:
        items: list[AppItem] = []
        errors: list[str] = []
        seen: set[str] = set()
        for idx, raw in enumerate(data.get("items", [])):
            label = f"#{idx + 1}"
            if isinstance(raw, dict):
                label = f"#{idx + 1} '{raw.get('name') or raw.get('id') or '?'}'"
            errs = validate(raw, ITEM_SCHEMA, f"items[{idx}]")
            if errs:
                details = "\n    • ".join(str(e) for e in errs)
                errors.append(f"Öğe {label} atlandı:\n    • {details}")
                continue
            if raw["id"] in seen:
                errors.append(f"Öğe {label} atlandı: '{raw['id']}' kimliği birden fazla kez kullanılmış.")
                continue
            seen.add(raw["id"])
            items.append(AppItem.from_dict(raw))
        return items, errors

    def _update_backup(self) -> None:
        try:
            cur = self.apps_path.read_bytes()
            if self.backup_path.exists() and hashlib.sha256(
                self.backup_path.read_bytes()
            ).digest() == hashlib.sha256(cur).digest():
                return
            self.backup_path.write_bytes(cur)
        except OSError:
            pass  # yedek alınamaması uygulamayı durdurmamalı

    @property
    def read_only(self) -> bool:
        return self._read_only

    def set_favorite(self, item_id: str, value: bool) -> None:
        """Favori durumunu apps.json'a yazar (diğer alanlar/yorumlar korunur)."""
        with self._lock:
            if self._read_only or self._raw_apps is None:
                raise ConfigError(
                    "Yapılandırma kaydedilemedi",
                    "apps.json şu anda hatalı; launcher yedekten çalışıyor.",
                    "Önce apps.json'daki hatayı düzeltin.",
                    code="read_only",
                )
            for raw in self._raw_apps.get("items", []):
                if isinstance(raw, dict) and raw.get("id") == item_id:
                    raw["favorite"] = value
                    break
            else:
                raise ConfigError("Öğe bulunamadı", f"'{item_id}' apps.json içinde yok.")
            try:
                atomic_write_json(self.apps_path, self._raw_apps)
            except OSError as exc:
                raise ConfigError("apps.json yazılamadı", str(exc), code="write_failed") from exc

    def find_item_line(self, item_id: str) -> int:
        """Öğenin apps.json'daki satır numarası (düzenleyicide doğrudan açmak için)."""
        try:
            for no, line in enumerate(self.apps_path.read_text(encoding="utf-8").splitlines(), 1):
                if f'"{item_id}"' in line and '"id"' in line:
                    return no
        except OSError:
            pass
        return 1

    # ------------------------------------------------------------------ #
    # settings.json
    # ------------------------------------------------------------------ #
    def load_settings(self) -> tuple[Settings, list[str]]:
        errors: list[str] = []
        if not self.settings_path.exists():
            try:
                atomic_write_json(self.settings_path, DEFAULT_SETTINGS)
            except OSError:
                pass
            return Settings.from_dict(DEFAULT_SETTINGS), [
                "settings.json bulunamadı; varsayılan ayarlarla oluşturuldu."
            ]
        data, err = self._read_json(self.settings_path)
        if err is not None:
            return Settings.from_dict(DEFAULT_SETTINGS), [
                f"Ayar hatası: {err}. Varsayılan ayarlar kullanılıyor."
            ]
        schema_errs = validate(data, SETTINGS_SCHEMA)
        if schema_errs:
            errors.extend(f"settings.json: {e}" for e in schema_errs)
            data = self._drop_bad_settings(data, schema_errs)
            errors.append("Hatalı ayarlar yok sayıldı; yerlerine varsayılan değerler kullanılıyor.")
        merged = {**DEFAULT_SETTINGS, **data}
        return Settings.from_dict(merged), errors

    @staticmethod
    def _drop_bad_settings(data: Any, schema_errs: list) -> dict[str, Any]:
        """Yalnızca hatalı ayarları (veya hatalı tek bir sürücüyü) atar, gerisini korur."""
        if not isinstance(data, dict):
            return {}
        allowed = SETTINGS_SCHEMA["properties"]
        bad_keys: set[str] = set()
        bad_drives: set[str] = set()
        for e in schema_errs:
            parts = e.path.split(".") if e.path else []
            if not parts:
                continue
            if parts[0] == "drives" and len(parts) >= 2:
                bad_drives.add(parts[1])
            else:
                bad_keys.add(parts[0])
        clean = {
            k: v for k, v in data.items()
            if (k in allowed or k.startswith("_")) and k not in bad_keys
        }
        if isinstance(clean.get("drives"), dict):
            clean["drives"] = {
                k: v for k, v in clean["drives"].items()
                if k not in bad_drives and (k.startswith("_") or isinstance(v, dict))
            }
        elif "drives" in clean:
            clean.pop("drives")
        return clean
