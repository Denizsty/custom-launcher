"""Veri modelleri: apps.json öğeleri, OS profilleri ve ayarlar."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any

CATEGORIES = ("Oyun", "Araç", "Proje", "Sunucu", "Script", "Web")
PROFILE_TYPES = ("executable", "command", "url", "script")
OS_NAMES = ("linux", "windows")
OS_OVERRIDES = ("auto", *OS_NAMES)

CATEGORY_ICONS = {
    "Oyun": "🎮",
    "Araç": "🛠",
    "Proje": "📁",
    "Sunucu": "🖥",
    "Script": "📜",
    "Web": "🌐",
}

OS_LABELS = {"linux": "Linux", "windows": "Windows"}


class Status(str, Enum):
    """Bir kartın canlı durumu."""

    READY = "ready"
    STARTING = "starting"
    RUNNING = "running"
    MISSING = "missing"          # yol / dosya bulunamadı
    UNMOUNTED = "unmounted"      # gereken sürücü bağlı değil
    NO_PROFILE = "no_profile"    # aktif OS için profil yok
    ERROR = "error"

    @property
    def label(self) -> str:
        return STATUS_LABELS[self]


STATUS_LABELS = {
    Status.READY: "Hazır",
    Status.STARTING: "Başlatılıyor…",
    Status.RUNNING: "Çalışıyor",
    Status.MISSING: "Yol Bulunamadı",
    Status.UNMOUNTED: "Sürücü Bağlı Değil",
    Status.NO_PROFILE: "Profil Yok",
    Status.ERROR: "Hata",
}


@dataclass
class Profile:
    """Bir öğenin belirli bir işletim sistemindeki çalıştırma tanımı."""

    type: str
    target: str
    args: list[str] = field(default_factory=list)
    working_dir: str | None = None
    env: dict[str, str] = field(default_factory=dict)
    pre_commands: list[str] = field(default_factory=list)
    post_commands: list[str] = field(default_factory=list)
    require_mount: str | None = None
    check_path: str | None = None
    interpreter: str | None = None
    timeout: float | None = None

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Profile":
        return cls(
            type=data["type"],
            target=data["target"],
            args=list(data.get("args") or []),
            working_dir=data.get("working_dir") or None,
            env=dict(data.get("env") or {}),
            pre_commands=list(data.get("pre_commands") or []),
            post_commands=list(data.get("post_commands") or []),
            require_mount=data.get("require_mount") or None,
            check_path=data.get("check_path") or None,
            interpreter=data.get("interpreter") or None,
            timeout=data.get("timeout"),
        )


@dataclass
class AppItem:
    """apps.json içindeki tek bir kart."""

    id: str
    name: str
    category: str
    description: str = ""
    tags: list[str] = field(default_factory=list)
    favorite: bool = False
    os_override: str = "auto"
    icon: str | None = None
    profiles: dict[str, Profile] = field(default_factory=dict)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "AppItem":
        return cls(
            id=data["id"],
            name=data["name"],
            category=data["category"],
            description=data.get("description", ""),
            tags=list(data.get("tags") or []),
            favorite=bool(data.get("favorite", False)),
            os_override=data.get("os_override", "auto"),
            icon=data.get("icon"),
            profiles={
                os_name: Profile.from_dict(p)
                for os_name, p in (data.get("profiles") or {}).items()
                if not os_name.startswith("_")
            },
        )

    def effective_os(self, current_os: str) -> str:
        """Hangi profilin kullanılacağını belirler (os_override 'auto' ise aktif OS)."""
        return current_os if self.os_override == "auto" else self.os_override

    def profile_for(self, current_os: str) -> Profile | None:
        return self.profiles.get(self.effective_os(current_os))


@dataclass
class DriveSpec:
    """Dual-boot sürücü tanımı: aynı diskin her OS'teki kök yolu."""

    name: str
    label: str = ""
    linux: str | None = None
    windows: str | None = None
    device: str | None = None  # Linux'ta udisksctl ile bağlamak için blok aygıtı

    def root_for(self, os_name: str) -> str | None:
        return self.linux if os_name == "linux" else self.windows

    @property
    def display(self) -> str:
        return self.label or self.name


@dataclass
class Settings:
    """config/settings.json içeriği (varsayılanlarla birleştirilmiş)."""

    drives: dict[str, DriveSpec] = field(default_factory=dict)
    command_timeout: float = 60.0
    stop_grace_seconds: float = 5.0
    confirm_dangerous: bool = True
    dry_run: bool = False
    recent_limit: int = 8
    editor: str = ""
    log_max_lines: int = 5000
    status_refresh_seconds: float = 5.0
    shell_linux: str = "/bin/bash"
    hide_unsupported: bool = True  # aktif OS için profili olmayan kartları gizle

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Settings":
        drives = {
            name: DriveSpec(
                name=name,
                label=spec.get("label", ""),
                linux=spec.get("linux"),
                windows=spec.get("windows"),
                device=spec.get("device"),
            )
            for name, spec in (data.get("drives") or {}).items()
            if not name.startswith("_")
        }
        defaults = cls()
        return cls(
            drives=drives,
            command_timeout=float(data.get("command_timeout", defaults.command_timeout)),
            stop_grace_seconds=float(data.get("stop_grace_seconds", defaults.stop_grace_seconds)),
            confirm_dangerous=bool(data.get("confirm_dangerous", defaults.confirm_dangerous)),
            dry_run=bool(data.get("dry_run", defaults.dry_run)),
            recent_limit=int(data.get("recent_limit", defaults.recent_limit)),
            editor=data.get("editor", defaults.editor) or "",
            log_max_lines=int(data.get("log_max_lines", defaults.log_max_lines)),
            status_refresh_seconds=float(
                data.get("status_refresh_seconds", defaults.status_refresh_seconds)
            ),
            shell_linux=data.get("shell_linux", defaults.shell_linux) or "/bin/bash",
            hide_unsupported=bool(data.get("hide_unsupported", defaults.hide_unsupported)),
        )
