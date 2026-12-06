"""v1.8: büyük ekran modu + oyun kolu, Discord "Oynuyor" durumu, eklentiler ve şablonlar."""

from __future__ import annotations

import time

from PySide6.QtCore import QObject, Signal
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QLabel,
    QLineEdit,
    QMenu,
    QVBoxLayout,
)

from .. import strings as T
from ..core.models import Status


class _PadSignal(QObject):
    event = Signal(str)  # oyun kolu thread'inden GUI thread'ine


class V18Mixin:
    def _setup_v18(self) -> None:
        self._big = None
        self._pad = None
        self._pad_signal = _PadSignal()
        self._pad_signal.event.connect(self._on_pad_event)
        self._discord = None
        self._discord_started: dict[str, float] = {}
        self._plugins = None
        QShortcut(QKeySequence("F11"), self, activated=self.open_bigscreen)
        self.bridge.status.connect(self._v18_on_status)
        self.bridge.finished.connect(self._v18_on_finished)
        self._apply_v18_settings()
        self._load_plugins()

    def _apply_v18_settings(self) -> None:
        """Ayarlar değişince oyun kolu ve Discord bağlantısını aç/kapat."""
        st = self.ctx.settings
        if st.gamepad and self._pad is None:
            from ..core.gamepad import GamepadReader

            self._pad = GamepadReader(self._pad_signal.event.emit)
            self._pad.start()
        elif not st.gamepad and self._pad is not None:
            self._pad.stop()
            self._pad = None
        want = st.discord_presence and bool(st.discord_client_id)
        if want and (self._discord is None or self._discord.client_id != st.discord_client_id):
            from ..core.discord_rpc import DiscordPresence

            if self._discord is not None:
                self._discord.close()
            self._discord = DiscordPresence(st.discord_client_id)
            self._update_presence()
        elif not want and self._discord is not None:
            self._discord.clear()
            self._discord.close()
            self._discord = None

    # --- Büyük ekran ---------------------------------------------------- #
    def open_bigscreen(self) -> None:
        if self._big is None:
            from .bigscreen import BigScreen

            self._big = BigScreen(self)
        self._big.open()

    def _on_pad_event(self, ev: str) -> None:
        big = self._big
        if big is not None and big.isVisible():
            big.handle(ev)
        elif ev == "start" and (self.isActiveWindow() or (self.quick.isVisible() if self.quick else False)):
            # Yalnızca launcher öndeyken açılır; oyun oynarken Start'a basmak bir şey yapmaz
            self.open_bigscreen()

    # --- Discord + eklenti olayları ------------------------------------- #
    def _v18_on_status(self, item_id: str, status_value: str, _message: str) -> None:
        if status_value != Status.RUNNING.value or item_id in self._discord_started:
            return
        self._discord_started[item_id] = time.time()
        self._update_presence()
        item = self.ctx.items_by_id.get(item_id)
        if self._plugins is not None and item is not None:
            self._plugins.emit("started", item)

    def _v18_on_finished(self, item_id: str, code, _runtime: float) -> None:
        self._discord_started.pop(item_id, None)
        self._update_presence()
        item = self.ctx.items_by_id.get(item_id)
        if self._plugins is not None and item is not None:
            self._plugins.emit("stopped", item, code)

    def _update_presence(self) -> None:
        if self._discord is None:
            return
        # Yalnızca oyunlar gösterilir; en son açılan oyun önceliklidir
        games = [(t, i) for i, t in self._discord_started.items()
                 if (it := self.ctx.items_by_id.get(i)) is not None and it.category == "Oyun"]
        if games:
            started, item_id = max(games)
            self._discord.set(self.ctx.items_by_id[item_id].name, started)
        else:
            self._discord.clear()

    # --- Eklentiler ------------------------------------------------------ #
    def _load_plugins(self) -> None:
        from ..core.plugins import PluginHost, PluginManager

        host = PluginHost(
            log=self._log_system,
            items=lambda: self.ctx.items,
            launch=self.activate_item,
            stop=self.request_stop,
            is_running=self.ctx.runner.is_running,
            notify=lambda m: self.notify("Custom Launcher", m),
        )
        self._plugins = PluginManager(self.ctx.root / "plugins", self.ctx.data_dir, host)
        try:
            self._plugins.ensure_dir()
        except OSError:
            pass
        if not self.ctx.settings.plugins_enabled:
            return
        for info in self._plugins.load_all():
            if info.ok:
                self._log_system(T.PLUGIN_LOADED.format(name=info.name))
            else:
                self._log_system(T.PLUGIN_FAILED.format(name=info.name, err=info.error))
        self._plugins.emit("ready")

    def plugin_menu(self, parent) -> QMenu | None:
        """Eklentilerin eklediği eylemler (tepsi ve ＋ menüsünde)."""
        if self._plugins is None or not self._plugins.host.actions:
            return None
        menu = QMenu("🧩 " + T.SET_PLUGINS.split(" (")[0], parent)
        for n, (plugin, label, _fn) in enumerate(self._plugins.host.actions):
            menu.addAction(f"{label}   · {plugin}", lambda n=n: self._plugins.run_action(n))
        return menu

    def open_plugins_folder(self) -> None:
        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QDesktopServices

        if self._plugins is not None:
            self._plugins.ensure_dir()
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(self._plugins.dir)))

    # --- Şablonlar ------------------------------------------------------- #
    def add_from_template(self) -> None:
        from ..core.templates import load_templates

        templates = load_templates(self.ctx.app_dir / "assets" / "templates", self.ctx.root / "templates")
        if not templates:
            self.statusBar().showMessage(T.TPL_NONE, 4000)
            return
        dlg = QDialog(self)
        dlg.setWindowTitle(T.TPL_TITLE)
        dlg.setMinimumWidth(460)
        lay = QVBoxLayout(dlg)
        pick = QComboBox()
        for t in templates:
            pick.addItem(t.name, t.id)
        desc = QLabel()
        desc.setWordWrap(True)
        desc.setObjectName("Muted")
        form_host = QFormLayout()
        fields: dict[str, QLineEdit] = {}
        lay.addWidget(pick)
        lay.addWidget(desc)
        lay.addLayout(form_host)

        def show(_i: int = 0) -> None:
            t = templates[pick.currentIndex()]
            desc.setText(t.description)
            while form_host.rowCount():
                form_host.removeRow(0)
            fields.clear()
            for p in t.params:
                edit = QLineEdit(p.default)
                fields[p.key] = edit
                form_host.addRow(p.label, edit)

        pick.currentIndexChanged.connect(show)
        show()
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(dlg.accept)
        buttons.rejected.connect(dlg.reject)
        lay.addWidget(buttons)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        t = templates[pick.currentIndex()]
        raw = t.render({k: e.text().strip() for k, e in fields.items()})
        raw["id"] = self.ctx.config.unique_id(raw["id"])
        new = self._open_editor(raw, T.ED_TITLE_NEW)  # kullanıcı son hâlini görüp kaydeder
        if new and self._config_write(lambda: self.ctx.config.add_items([new])):
            self.statusBar().showMessage(T.MSG_SAVED.format(n=new["name"]), 4000)

    def _shutdown_v18(self) -> None:
        if self._plugins is not None:
            self._plugins.emit("quit")
        if self._pad is not None:
            self._pad.stop()
        if self._discord is not None:
            self._discord.clear()
            self._discord.close()
