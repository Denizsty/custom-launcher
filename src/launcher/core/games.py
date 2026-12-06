"""Oyun kütüphanelerini tarar: Steam (iki OS'in diskleri dahil), Heroic (Epic/GOG), Lutris.

Bulunan oyunlar `steam://rungameid/<id>`, `heroic://launch/...`, `lutris:rungameid/<id>`
URL'leriyle başlatılır; böylece aynı kart hem Linux'ta hem Windows'ta çalışır.
"""

from __future__ import annotations

import json
import os
import re
import sqlite3
import sys
from pathlib import Path
from typing import Any

from .models import DriveSpec
from .scanner import Candidate

# Oyun olmayan Steam araçları
_STEAM_SKIP = re.compile(r"proton|steam linux runtime|steamworks|redistributable|soundtrack|dedicated server|sdk$", re.I)


# --------------------------------------------------------------------------- #
# Basit VDF (Valve KeyValues) ayrıştırıcı
# --------------------------------------------------------------------------- #
_VDF_TOKEN = re.compile(r'"((?:[^"\\]|\\.)*)"|([{}])')


def parse_vdf(text: str) -> dict[str, Any]:
    stack: list[dict[str, Any]] = [{}]
    key: str | None = None
    for m in _VDF_TOKEN.finditer(text):
        string, brace = m.group(1), m.group(2)
        if brace == "{":
            new: dict[str, Any] = {}
            stack[-1][key or ""] = new
            stack.append(new)
            key = None
        elif brace == "}":
            if len(stack) > 1:
                stack.pop()
            key = None
        elif key is None:
            key = string.replace("\\\\", "\\")
        else:
            stack[-1][key] = string.replace("\\\\", "\\")
            key = None
    return stack[0]


def to_alias_path(path: str, drives: dict[str, DriveSpec], os_name: str) -> str:
    """'/run/media/u/WIN/Games' → '${WIN_C}/Games' (yol bir sürücü kökünün altındaysa)."""
    norm = path.replace("\\", "/")
    best = None
    for spec in drives.values():
        root = (spec.root_for(os_name) or "").replace("\\", "/").rstrip("/")
        if root and (norm == root or norm.lower().startswith(root.lower() + "/")):
            if best is None or len(root) > len(best[1]):
                best = (spec.name, root)
    if best:
        return "${" + best[0] + "}" + norm[len(best[1]):]
    return norm


# --------------------------------------------------------------------------- #
# Steam
# --------------------------------------------------------------------------- #
def steam_roots(os_name: str, drives: dict[str, DriveSpec]) -> list[Path]:
    home = Path.home()
    roots: list[Path] = []
    if os_name == "linux":
        roots += [home / ".steam/steam", home / ".local/share/Steam",
                  home / ".var/app/com.valvesoftware.Steam/.local/share/Steam"]
    else:
        roots.append(Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")) / "Steam")
        try:
            import winreg  # type: ignore[import-not-found]

            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam") as k:
                roots.insert(0, Path(winreg.QueryValueEx(k, "SteamPath")[0]))
        except OSError:
            pass
    # Diğer işletim sisteminin diskindeki Steam (ör. Linux'tan bağlı Windows C:)
    for spec in drives.values():
        root = spec.root_for(os_name)
        if root:
            roots.append(Path(root) / "Program Files (x86)" / "Steam")
    unique, seen = [], set()
    for r in roots:
        try:
            key = r.resolve()
        except OSError:
            continue
        if (r / "steamapps").is_dir() and key not in seen:
            seen.add(key)
            unique.append(r)
    return unique


def _steam_cover(root: Path, appid: str) -> str | None:
    cache = root / "appcache" / "librarycache"
    for p in (cache / appid / "library_600x900.jpg", cache / f"{appid}_library_600x900.jpg",
              cache / appid / "header.jpg", cache / f"{appid}_header.jpg"):
        if p.is_file():
            return str(p)
    folder = cache / appid
    if folder.is_dir():  # yeni düzende dosyalar alt klasörlerde (hash adlı) olabilir
        for p in folder.rglob("library_600x900*.jpg"):
            return str(p)
    return None


def scan_steam(os_name: str, drives: dict[str, DriveSpec]) -> list[Candidate]:
    found: dict[str, Candidate] = {}
    for root in steam_roots(os_name, drives):
        libraries = {root / "steamapps"}
        try:
            vdf = parse_vdf((root / "steamapps" / "libraryfolders.vdf").read_text(encoding="utf-8", errors="replace"))
            for entry in (vdf.get("libraryfolders") or {}).values():
                if isinstance(entry, dict) and entry.get("path"):
                    libraries.add(Path(entry["path"]) / "steamapps")
        except OSError:
            pass
        for lib in libraries:
            if not lib.is_dir():
                continue
            for manifest in lib.glob("appmanifest_*.acf"):
                try:
                    state = parse_vdf(manifest.read_text(encoding="utf-8", errors="replace")).get("AppState", {})
                except OSError:
                    continue
                appid, name = state.get("appid"), state.get("name")
                if not appid or not name or appid in found or _STEAM_SKIP.search(name):
                    continue
                install = lib / "common" / state.get("installdir", "")
                profile: dict[str, Any] = {"type": "url", "target": f"steam://rungameid/{appid}"}
                if install.is_dir():
                    profile["check_path"] = to_alias_path(str(install), drives, os_name)
                cand = Candidate(name=name, category="Oyun", source="steam", os_name=os_name, profile=profile,
                                 description=f"Steam · {lib.parent}", icon=_steam_cover(root, appid), tags=["steam"])
                cand.key = f"steam|{appid}"
                found[appid] = cand
    return list(found.values())


# --------------------------------------------------------------------------- #
# Heroic (Epic / GOG) ve Lutris
# --------------------------------------------------------------------------- #
def _heroic_dirs(os_name: str) -> list[Path]:
    home = Path.home()
    if os_name == "windows":
        return [Path(os.environ.get("APPDATA", home)) / "heroic"]
    return [home / ".config/heroic", home / ".var/app/com.heroicgameslauncher.hgl/config/heroic"]


def scan_heroic(os_name: str) -> list[Candidate]:
    out: list[Candidate] = []
    for base in _heroic_dirs(os_name):
        sources = [
            (base / "legendaryConfig/legendary/installed.json", "legendary", "Epic"),
            (base / "gog_store/installed.json", "gog", "GOG"),
        ]
        for path, runner, store in sources:
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            entries = data.get("installed", data) if isinstance(data, dict) else data
            if isinstance(entries, dict):
                entries = [dict(v, appName=k) if isinstance(v, dict) else {"appName": k} for k, v in entries.items()]
            for e in entries or []:
                app = e.get("appName") or e.get("app_name")
                if not app:
                    continue
                name = e.get("title") or e.get("name") or app
                cand = Candidate(name=name, category="Oyun", source="heroic", os_name=os_name,
                                 profile={"type": "url", "target": f"heroic://launch/{runner}/{app}"},
                                 description=f"Heroic · {store}", tags=["heroic", store.lower()])
                cand.key = f"heroic|{runner}|{app}"
                out.append(cand)
    return out


def scan_lutris(os_name: str) -> list[Candidate]:
    if os_name != "linux":
        return []
    home = Path.home()
    out: list[Candidate] = []
    for db in (home / ".local/share/lutris/pga.db", home / ".var/app/net.lutris.Lutris/data/lutris/pga.db"):
        if not db.is_file():
            continue
        try:
            con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
            rows = con.execute("SELECT id, name, runner FROM games WHERE installed = 1").fetchall()
            con.close()
        except sqlite3.Error:
            continue
        for gid, name, runner in rows:
            cand = Candidate(name=name, category="Oyun", source="lutris", os_name="linux",
                             profile={"type": "url", "target": f"lutris:rungameid/{gid}"},
                             description=f"Lutris · {runner or ''}".strip(" ·"), tags=["lutris"])
            cand.key = f"lutris|{gid}"
            out.append(cand)
    return out


def scan_games(os_name: str, drives: dict[str, DriveSpec]) -> list[Candidate]:
    games = scan_steam(os_name, drives) + scan_heroic(os_name) + scan_lutris(os_name)
    return sorted(games, key=lambda c: c.name.casefold())


if __name__ == "__main__":  # hızlı elle deneme: python -m launcher.core.games
    for g in scan_games("windows" if sys.platform.startswith("win") else "linux", {}):
        print(g.source, g.name, g.profile, g.icon)
