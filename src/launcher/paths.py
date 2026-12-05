"""Uygulama dizini (kod + assets) ile kullanıcı dizininin (config + data) ayrımı.

- APP_DIR : Kod, tema, ikonlar ve örnek yapılandırma. PyInstaller ile paketlendiyse
            geçici açma dizini (sys._MEIPASS), değilse repo kökü.
- Kullanıcı kökü (config/ ve data/ burada):
    1. --root ile verilen dizin
    2. CUSTOM_LAUNCHER_HOME ortam değişkeni
    3. Taşınabilir/geliştirici modu: APP_DIR/config/apps.json varsa APP_DIR
    4. Linux: $XDG_CONFIG_HOME/custom-launcher (varsayılan ~/.config/custom-launcher)
       Windows: %APPDATA%\\CustomLauncher
"""

from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path

FROZEN = bool(getattr(sys, "frozen", False))
APP_DIR = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[2]))


def user_root() -> Path:
    env = os.environ.get("CUSTOM_LAUNCHER_HOME")
    if env:
        return Path(env).expanduser()
    if sys.platform.startswith("win"):
        base = os.environ.get("APPDATA") or str(Path.home() / "AppData" / "Roaming")
        return Path(base) / "CustomLauncher"
    base = os.environ.get("XDG_CONFIG_HOME") or str(Path.home() / ".config")
    return Path(base) / "custom-launcher"


def resolve_root(cli_root: Path | None) -> Path:
    if cli_root is not None:
        return cli_root.expanduser().resolve()
    if os.environ.get("CUSTOM_LAUNCHER_HOME"):
        return user_root()
    if not FROZEN and (APP_DIR / "config" / "apps.json").exists():
        return APP_DIR  # taşınabilir / geliştirici modu
    return user_root()


def example_config() -> Path:
    return APP_DIR / "config" / "apps.example.json"


def bootstrap(root: Path) -> list[str]:
    """İlk çalıştırmada kullanıcı dizinini hazırlar; yapılanları döndürür."""
    notes: list[str] = []
    (root / "config").mkdir(parents=True, exist_ok=True)
    (root / "data" / "logs").mkdir(parents=True, exist_ok=True)
    if root == APP_DIR:
        return notes
    for name in ("apps", "settings"):
        target = root / "config" / f"{name}.json"
        source = APP_DIR / "config" / f"{name}.example.json"
        if not target.exists() and source.exists():
            shutil.copy2(source, target)
            notes.append(f"İlk çalıştırma: örnek {name}.json oluşturuldu → {target}")
    return notes
