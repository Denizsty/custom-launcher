"""Yapılandırma yedekleri, zip ile dışa/içe aktarma ve ortak diske taşıma.

* Her başarılı yüklemede apps.json değiştiyse data/backups/ altına zaman damgalı kopya alınır
  (son 30 kopya tutulur). Geri yüklemeden önce mevcut hâl de yedeklenir; işlem geri alınabilir.
* Zip: config/apps.json, config/settings.json, data/history.json.
* Ortak disk: config/ ve data/ hedef klasöre kopyalanır, varsayılan kullanıcı dizinine
  location.json yazılır. İki işletim sisteminde de aynı klasör gösterilirse liste ortaklaşır.
"""

from __future__ import annotations

import hashlib
import json
import shutil
import zipfile
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from ..i18n import _
from .config import atomic_write_json
from .errors import ConfigError
from .schema import APPS_ROOT_SCHEMA, validate

KEEP = 30
ZIP_FILES = ("config/apps.json", "config/settings.json", "data/history.json")


@dataclass
class Snapshot:
    path: Path
    when: datetime
    items: int


def _digest(path: Path) -> str:
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest()
    except OSError:
        return ""


def backups_dir(root: Path) -> Path:
    return root / "data" / "backups"


def snapshot(root: Path, reason: str = "auto") -> Path | None:
    """apps.json son yedekten farklıysa yeni bir yedek alır."""
    apps = root / "config" / "apps.json"
    if not apps.is_file():
        return None
    folder = backups_dir(root)
    folder.mkdir(parents=True, exist_ok=True)
    existing = sorted(folder.glob("apps-*.json"))
    if existing and _digest(existing[-1]) == _digest(apps):
        return None
    target = folder / f"apps-{datetime.now().strftime('%Y%m%d-%H%M%S')}-{reason}.json"
    shutil.copy2(apps, target)
    for old in sorted(folder.glob("apps-*.json"))[:-KEEP]:
        old.unlink(missing_ok=True)
    return target


def list_snapshots(root: Path) -> list[Snapshot]:
    out: list[Snapshot] = []
    for path in sorted(backups_dir(root).glob("apps-*.json"), reverse=True):
        try:
            when = datetime.strptime("-".join(path.stem.split("-")[1:3]), "%Y%m%d-%H%M%S")
            items = len(json.loads(path.read_text(encoding="utf-8")).get("items", []))
        except (ValueError, OSError, AttributeError):
            continue
        out.append(Snapshot(path, when, items))
    return out


def _validate_apps_text(text: str, name: str) -> dict:
    try:
        data = json.loads(text)
    except ValueError as exc:
        raise ConfigError(_("Geçersiz yedek", "Invalid backup"), f"{name}: {exc}") from exc
    errs = validate(data, APPS_ROOT_SCHEMA)
    if errs:
        raise ConfigError(_("Geçersiz yedek", "Invalid backup"), "; ".join(map(str, errs)))
    return data


def restore(root: Path, snap: Path) -> None:
    data = _validate_apps_text(snap.read_text(encoding="utf-8"), snap.name)
    snapshot(root, "before-restore")
    atomic_write_json(root / "config" / "apps.json", data)


def export_zip(root: Path, dest: Path) -> int:
    count = 0
    with zipfile.ZipFile(dest, "w", zipfile.ZIP_DEFLATED) as zf:
        for rel in ZIP_FILES:
            src = root / rel
            if src.is_file():
                zf.write(src, rel)
                count += 1
    return count


def import_zip(root: Path, src: Path) -> int:
    try:
        zf = zipfile.ZipFile(src)
    except (zipfile.BadZipFile, OSError) as exc:
        raise ConfigError(_("Zip açılamadı", "Could not open the zip"), str(exc)) from exc
    with zf:
        names = set(zf.namelist())
        if "config/apps.json" not in names:
            raise ConfigError(_("Geçersiz yedek", "Invalid backup"),
                              _("Zip içinde config/apps.json yok.", "config/apps.json is missing from the zip."))
        _validate_apps_text(zf.read("config/apps.json").decode("utf-8"), "apps.json")
        snapshot(root, "before-import")
        count = 0
        for rel in ZIP_FILES:  # yalnızca bilinen dosyalar; zip içindeki başka yollar yok sayılır
            if rel in names:
                target = root / rel
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(zf.read(rel))
                count += 1
    return count


def move_config(current_root: Path, new_root: Path, pointer_file: Path) -> None:
    """config/ ve data/ klasörlerini yeni yere kopyalar ve konum işaretçisini yazar."""
    new_root = new_root.expanduser()
    if new_root.resolve() == current_root.resolve():
        return
    new_root.mkdir(parents=True, exist_ok=True)
    for sub in ("config", "data"):
        src = current_root / sub
        if src.is_dir():
            dst = new_root / sub
            if (dst / "apps.json").exists() and sub == "config":
                continue  # hedefte zaten yapılandırma var (diğer OS'ten): onu kullan, üzerine yazma
            shutil.copytree(src, dst, dirs_exist_ok=True)
    atomic_write_json(pointer_file, {"root": str(new_root)})


def reset_location(pointer_file: Path) -> None:
    pointer_file.unlink(missing_ok=True)
