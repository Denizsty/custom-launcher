"""Flatpak içinde çalışırken ana sistemdeki (host) programlara erişim.

Flatpak korumalı alanında /usr, /bin gibi dizinler çalışma zamanına (runtime) aittir; launcher'ın
başlattığı programlar ise ana sistemdedir. Bu yüzden:
  * Komutlar `flatpak-spawn --host` ile ana sistemde çalıştırılır
    (manifestte --talk-name=org.freedesktop.Flatpak izni gerekir).
  * PATH araması ana sistemde yapılır (`which`), sonuç önbelleğe alınır.
  * /usr, /bin… altındaki yollar ana sistemin kopyasında (/run/host) denetlenir.

Flatpak dışında tüm fonksiyonlar standart davranışa (shutil.which, os.path.exists) düşer.
"""

from __future__ import annotations

import functools
import os
import shutil
import subprocess

_HOST_ONLY = ("/usr/", "/bin/", "/sbin/", "/lib/", "/lib64/", "/etc/")


@functools.lru_cache(maxsize=1)
def in_flatpak() -> bool:
    return os.path.exists("/.flatpak-info") and bool(os.environ.get("FLATPAK_ID"))


@functools.lru_cache(maxsize=512)
def _host_which(name: str) -> str | None:
    try:
        cp = subprocess.run(["flatpak-spawn", "--host", "which", name], capture_output=True, text=True,
                            timeout=5, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError):
        return None
    out = cp.stdout.strip().splitlines()
    return out[0] if cp.returncode == 0 and out else None


def which(name: str) -> str | None:
    found = shutil.which(name)
    if found or not in_flatpak():
        return found
    return _host_which(name)


def host_path(path: str) -> str:
    """Ana sistemin /usr, /etc… yolunu korumalı alandan okunabilir hâle getirir."""
    if in_flatpak() and path.startswith(_HOST_ONLY) and os.path.exists("/run/host" + path):
        return "/run/host" + path
    return path


def exists(path: str) -> bool:
    return os.path.exists(host_path(path))


def wrap_argv(argv: list[str], cwd: str | None, env: dict[str, str] | None) -> list[str]:
    """Flatpak'taysa komutu ana sistemde çalıştıracak şekilde sarar; değilse aynen döndürür."""
    if not in_flatpak():
        return argv
    out = ["flatpak-spawn", "--host", "--watch-bus"]
    if cwd:
        out.append(f"--directory={cwd}")
    for key, value in (env or {}).items():
        if key.startswith(("LAUNCHER_", "STEAM_", "WINE", "PROTON", "DXVK", "MANGOHUD", "PYTHON")) or key in (
                "DISPLAY", "WAYLAND_DISPLAY", "LANG"):
            out.append(f"--env={key}={value}")
    return [*out, *argv]


def wrap_shell(cmd: str, cwd: str | None, env: dict[str, str] | None) -> tuple[list[str] | str, bool]:
    """Kabuk komutu: (çalıştırılacak şey, shell=True mu)."""
    if not in_flatpak():
        return cmd, True
    return wrap_argv(["/bin/sh", "-c", cmd], cwd, env), False
