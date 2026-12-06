"""Eklenti sistemi (Qt'siz çekirdek).

<kök>/plugins/*.py dosyaları, ayarlarda "plugins_enabled": true ise açılışta yüklenir.
Her eklenti bir `setup(api)` fonksiyonu tanımlar:

    def setup(api):
        api.log("Merhaba!")
        api.on("started", lambda item: api.log(f"{item.name} açıldı"))
        api.on("stopped", lambda item, code: ...)
        api.add_action("Hepsini durdur", lambda: [api.stop(i.id) for i in api.items()])

Olaylar: "started" (item), "stopped" (item, çıkış_kodu), "ready" (), "quit" ().
Eklentiler launcher ile aynı izinlerle çalışan Python kodudur — yalnızca güvendiğiniz dosyaları koyun.
Bir eklentideki hata diğerlerini veya launcher'ı etkilemez; günlüğe yazılır.
"""

from __future__ import annotations

import importlib.util
import logging
import sys
import traceback
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

log = logging.getLogger(__name__)

EVENTS = ("started", "stopped", "ready", "quit")

EXAMPLE = '''"""Örnek eklenti: ".py" uzantısıyla kaydedin. Ayarlar → Gelişmiş → "Eklentileri yükle".

Example plugin: save with a ".py" extension. Settings → Advanced → "Load plugins".
"""


def setup(api):
    api.log("Örnek eklenti hazır / example plugin ready")

    def started(item):
        api.log(f"▶ {item.name}")

    def stopped(item, code):
        api.log(f"■ {item.name} (exit {code})")

    api.on("started", started)
    api.on("stopped", stopped)
    api.add_action("Çalışanları listele / List running",
                   lambda: api.log(", ".join(i.name for i in api.items() if api.is_running(i.id)) or "—"))
'''


@dataclass
class PluginInfo:
    name: str
    path: Path
    ok: bool
    error: str = ""


@dataclass
class PluginHost:
    """Eklentilerin gördüğü API'nin arkasındaki uygulama işlevleri (UI tarafından doldurulur)."""

    log: Callable[[str], None]
    items: Callable[[], list]
    launch: Callable[[str], None]
    stop: Callable[[str], None]
    is_running: Callable[[str], bool]
    notify: Callable[[str], None] = lambda _m: None
    handlers: dict[str, list[tuple[str, Callable]]] = field(default_factory=lambda: {e: [] for e in EVENTS})
    actions: list[tuple[str, str, Callable[[], Any]]] = field(default_factory=list)  # (eklenti, etiket, fn)


class PluginAPI:
    """Tek bir eklentiye verilen nesne. Sürüm: api.version."""

    version = 1

    def __init__(self, host: PluginHost, name: str, data_dir: Path):
        self._host = host
        self.name = name
        self.data_dir = data_dir  # eklentinin kendi dosyaları için (ilk kullanımda oluşturun)

    def log(self, message: str) -> None:
        self._host.log(f"[{self.name}] {message}")

    def notify(self, message: str) -> None:
        self._host.notify(f"{self.name}: {message}")

    def on(self, event: str, fn: Callable) -> None:
        if event not in EVENTS:
            raise ValueError(f"bilinmeyen olay: {event} (geçerli: {', '.join(EVENTS)})")
        self._host.handlers[event].append((self.name, fn))

    def add_action(self, label: str, fn: Callable[[], Any]) -> None:
        self._host.actions.append((self.name, label, fn))

    def items(self) -> list:
        return list(self._host.items())

    def launch(self, item_id: str) -> None:
        self._host.launch(item_id)

    def stop(self, item_id: str) -> None:
        self._host.stop(item_id)

    def is_running(self, item_id: str) -> bool:
        return bool(self._host.is_running(item_id))


class PluginManager:
    def __init__(self, plugins_dir: Path, data_dir: Path, host: PluginHost):
        self.dir = plugins_dir
        self.data_dir = data_dir
        self.host = host
        self.loaded: list[PluginInfo] = []

    def ensure_dir(self) -> None:
        self.dir.mkdir(parents=True, exist_ok=True)
        example = self.dir / "ornek_eklenti.py.example"
        if not example.exists():
            example.write_text(EXAMPLE, encoding="utf-8")

    def load_all(self) -> list[PluginInfo]:
        self.loaded = []
        if not self.dir.is_dir():
            return self.loaded
        for path in sorted(self.dir.glob("*.py")):
            if path.name.startswith("_"):
                continue
            self.loaded.append(self._load(path))
        return self.loaded

    def _load(self, path: Path) -> PluginInfo:
        name = path.stem
        mod_name = f"custom_launcher_plugin_{name}"
        try:
            spec = importlib.util.spec_from_file_location(mod_name, path)
            if spec is None or spec.loader is None:
                raise ImportError("yüklenemedi")
            module = importlib.util.module_from_spec(spec)
            sys.modules[mod_name] = module
            spec.loader.exec_module(module)
            setup = getattr(module, "setup", None)
            if not callable(setup):
                raise AttributeError("setup(api) fonksiyonu yok")
            setup(PluginAPI(self.host, name, self.data_dir / "plugins" / name))
            log.info("Eklenti yüklendi: %s", path)
            return PluginInfo(name, path, True)
        except Exception as exc:  # noqa: BLE001 — eklenti hatası launcher'ı düşürmesin
            log.warning("Eklenti yüklenemedi: %s\n%s", path, traceback.format_exc())
            return PluginInfo(name, path, False, f"{type(exc).__name__}: {exc}")

    def emit(self, event: str, *args: Any) -> None:
        for plugin, fn in list(self.host.handlers.get(event, [])):
            try:
                fn(*args)
            except Exception as exc:  # noqa: BLE001
                self.host.log(f"[{plugin}] {event}: {type(exc).__name__}: {exc}")

    def run_action(self, index: int) -> None:
        plugin, label, fn = self.host.actions[index]
        try:
            fn()
        except Exception as exc:  # noqa: BLE001
            self.host.log(f"[{plugin}] {label}: {type(exc).__name__}: {exc}")
