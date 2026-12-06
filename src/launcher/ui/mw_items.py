"""Öğe ekleme / düzenleme / silme / sıralama, tarama, favori, hedef klasör.

MainWindow'a karıştırılır (mixin); self, MainWindow örneğidir.
"""

from __future__ import annotations
import os
from PySide6.QtWidgets import (
    QDialog,
    QMessageBox,
)
from .. import strings as T
from ..core.errors import LauncherError
from ..core.platform import mount_command
from .dialogs import show_error
from ..core.deepscan import full_scan
from ..core.games import scan_games
from ..core.scanner import scan_installed
from .editor import ItemEditorDialog
from .scan_dialog import ScanDialog


class ItemsMixin:
    def _config_write(self, fn) -> bool:
        """Yapılandırmayı değiştiren bir işlemi çalıştırır, sonra yeniden yükler."""
        try:
            fn()
        except LauncherError as err:
            show_error(self, "apps.json", err)
            return False
        self.reload_config()
        self._show_undo()
        return True

    def _open_editor(self, raw: dict | None, title: str) -> dict | None:
        dlg = ItemEditorDialog(self, raw, self.ctx.settings.drives, self.ctx.os_name, title, self.ctx.items)
        return dlg.result_raw if dlg.exec() == QDialog.DialogCode.Accepted else None

    def new_item(self) -> None:
        raw = self._open_editor(None, T.ED_TITLE_NEW)
        if raw and self._config_write(lambda: self.ctx.config.add_items([raw])):
            self.statusBar().showMessage(T.MSG_SAVED.format(n=raw["name"]), 4000)

    def edit_item(self, item_id: str) -> None:
        raw = self.ctx.config.raw_item(item_id)
        if raw is None:
            return
        new = self._open_editor(raw, T.ED_TITLE_EDIT.format(n=raw.get("name", item_id)))
        if new and self._config_write(lambda: self.ctx.config.update_item(item_id, new)):
            self.statusBar().showMessage(T.MSG_SAVED.format(n=new["name"]), 4000)

    def duplicate_item(self, item_id: str) -> None:
        raw = self.ctx.config.raw_item(item_id)
        if raw is None:
            return
        raw["name"] = f"{raw.get('name', '')} (2)"
        raw["id"] = self.ctx.config.unique_id(raw.get("id", "oge"))
        raw.pop("favorite", None)
        new = self._open_editor(raw, T.ED_TITLE_NEW)
        if new:
            self._config_write(lambda: self.ctx.config.add_items([new]))

    def delete_item(self, item_id: str) -> None:
        item = self.ctx.items_by_id.get(item_id)
        if item is None:
            return
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Warning)
        box.setWindowTitle(T.DEL_TITLE)
        box.setText(T.DEL_TEXT.format(n=item.name))
        yes = box.addButton(T.DEL_YES, QMessageBox.ButtonRole.DestructiveRole)
        box.setDefaultButton(box.addButton(T.DLG_CANCEL, QMessageBox.ButtonRole.RejectRole))
        box.exec()
        if box.clickedButton() is yes:
            self._config_write(lambda: self.ctx.config.delete_item(item_id))

    def move_item(self, item_id: str, before_id: str) -> None:
        self._config_write(lambda: self.ctx.config.move_item(item_id, before_id))

    def _offer_mount_before_scan(self) -> None:
        """Tam taramadan önce bağlı olmayan diskleri (ör. Windows diski) bağlamayı önerir."""
        from ..core.platform import drive_status

        pending = [(spec, mount_command(spec, self.ctx.os_name)) for spec in self.ctx.settings.drives.values()
                   if not drive_status(spec, self.ctx.os_name).mounted]
        pending = [(spec, cmd) for spec, cmd in pending if cmd]
        if not pending:
            return
        names = ", ".join(spec.display for spec, _cmd in pending)
        if QMessageBox.question(self, T.SCAN_TITLE_ALL, T.SCAN_MOUNT_ASK.format(d=names)) != QMessageBox.StandardButton.Yes:
            return
        import subprocess

        for spec, cmd in pending:
            try:
                cp = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
                self.log_panel.append("_sistem", "info" if cp.returncode == 0 else "error",
                                      (cp.stdout or cp.stderr).strip() or spec.display)
            except (OSError, subprocess.SubprocessError) as exc:
                self.log_panel.append("_sistem", "error", f"{spec.display}: {exc}")

    def scan_items(self, kind: str) -> None:
        os_name, drives = self.ctx.os_name, dict(self.ctx.settings.drives)
        if kind == "all":
            self._offer_mount_before_scan()
            title, fn = T.SCAN_TITLE_ALL, (lambda progress: full_scan(os_name, drives, progress))
        elif kind == "games":
            title, fn = T.SCAN_TITLE_GAMES, (lambda _progress: scan_games(os_name, drives))
        else:
            title, fn = T.SCAN_TITLE_PROGRAMS, (lambda _progress: scan_installed(os_name))
        dlg = ScanDialog(self, title, fn, self.ctx.items, os_name)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return

        def apply() -> None:
            if dlg.new_items:
                self.ctx.config.add_items(dlg.new_items)
            for item_id, profile in dlg.merges.items():
                raw = self.ctx.config.raw_item(item_id)
                if raw is not None:
                    raw.setdefault("profiles", {})[os_name] = profile
                    self.ctx.config.update_item(item_id, raw)

        if self._config_write(apply):
            self.statusBar().showMessage(T.MSG_ADDED.format(n=len(dlg.new_items), m=len(dlg.merges)), 6000)

    def open_target_folder(self, item_id: str) -> None:
        item = self.ctx.items_by_id.get(item_id)
        if item is None:
            return
        folder = None
        try:
            plan = self.ctx.plan(item)
            if plan.cwd and os.path.isdir(plan.cwd):
                folder = plan.cwd
            elif plan.main and plan.main.argv:
                for part in plan.main.argv:
                    if os.path.isabs(part) and os.path.exists(part):
                        folder = part if os.path.isdir(part) else os.path.dirname(part)
                        break
        except LauncherError:
            pass
        if folder:
            self._safe_open(folder)
        else:
            self.statusBar().showMessage(T.MSG_NO_FOLDER, 5000)

    def toggle_favorite(self, item_id: str, value: bool) -> None:
        item = self.ctx.items_by_id.get(item_id)
        if item is None:
            return
        try:
            self.ctx.config.set_favorite(item_id, value)
        except LauncherError as err:
            self.cards[item_id].star.setChecked(item.favorite)
            self.statusBar().showMessage(T.STATUS_FAVORITE_ERROR.format(err=err), 8000)
            return
        item.favorite = value
        self.cards[item_id].set_item(item)
        self._config_hash = self._hash_config()  # kendi yazdığımız değişiklik için yeniden yükleme yapma
        self._apply_filters()
