"""Öğe düzenleyici: apps.json'u elle yazmadan kart ekleme / düzenleme / çoğaltma.

Ham JSON üzerinde çalışır; formda olmayan alanlar ve '_' ile başlayan yorumlar korunur.
Diğer işletim sisteminin diskinden seçilen dosya yolları otomatik olarak sürücü takma adına
çevrilir (ör. /run/media/.../Games/x.exe → ${WIN_C}/Games/x.exe) ve iki OS'te de çalışır.
"""

from __future__ import annotations

import copy
import shlex
from pathlib import Path
from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QTabWidget,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from .. import strings as T
from ..core.config import slugify
from ..core.games import to_alias_path
from ..core.models import CATEGORIES, OS_LABELS, PROFILE_TYPES, DriveSpec, category_label
from ..core.schema import ITEM_SCHEMA, validate

_TYPE_LABELS = {
    "executable": ("Program (çalıştırılabilir dosya)", "Program (executable)"),
    "command": ("Kabuk komutu", "Shell command"),
    "script": ("Betik dosyası", "Script file"),
    "url": ("Web adresi / URL", "Web address / URL"),
}


def _lines(widget: QPlainTextEdit) -> list[str]:
    return [line.strip() for line in widget.toPlainText().splitlines() if line.strip()]


class _PathField(QWidget):
    """Metin kutusu + 'Gözat' butonu; seçilen yol sürücü takma adına çevrilir."""

    def __init__(self, convert, directory: bool = False, image: bool = False):
        super().__init__()
        self._convert = convert
        self._directory = directory
        self._image = image
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.edit = QLineEdit()
        btn = QToolButton()
        btn.setText("…")
        btn.setToolTip(T.ED_BROWSE)
        btn.clicked.connect(self._browse)
        lay.addWidget(self.edit, 1)
        lay.addWidget(btn)

    def _browse(self) -> None:
        start = self.edit.text() if Path(self.edit.text()).exists() else str(Path.home())
        if self._directory:
            path = QFileDialog.getExistingDirectory(self, T.ED_BROWSE, start)
        else:
            filt = "Images (*.png *.jpg *.jpeg *.svg *.ico *.webp)" if self._image else ""
            path, _sel = QFileDialog.getOpenFileName(self, T.ED_BROWSE, start, filt)
        if path:
            self.edit.setText(self._convert(path))

    def text(self) -> str:
        return self.edit.text().strip()

    def setText(self, text: str) -> None:  # noqa: N802
        self.edit.setText(text)


class ProfileEditor(QWidget):
    """Tek bir işletim sistemi profilinin formu."""

    def __init__(self, os_name: str, raw: dict[str, Any] | None, drives: dict[str, DriveSpec], convert):
        super().__init__()
        self.os_name = os_name
        self.original = copy.deepcopy(raw) if raw else {}
        outer = QVBoxLayout(self)
        self.enabled = QCheckBox(T.ED_PROFILE_ENABLED.format(o=OS_LABELS[os_name]))
        self.enabled.setChecked(raw is not None)
        outer.addWidget(self.enabled)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        self.body = QWidget()
        form = QFormLayout(self.body)
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        scroll.setWidget(self.body)
        outer.addWidget(scroll, 1)

        from ..i18n import _

        self.type = QComboBox()
        for t in PROFILE_TYPES:
            self.type.addItem(_(*_TYPE_LABELS[t]), t)
        self.target = _PathField(convert)
        self.args = QLineEdit()
        self.args.setPlaceholderText(T.ED_ARGS_HINT)
        self.working_dir = _PathField(convert, directory=True)
        self.env = QPlainTextEdit()
        self.env.setPlaceholderText("KEY=value")
        self.env.setFixedHeight(54)
        self.pre = QPlainTextEdit()
        self.pre.setPlaceholderText(T.ED_ONE_PER_LINE)
        self.pre.setFixedHeight(54)
        self.post = QPlainTextEdit()
        self.post.setPlaceholderText(T.ED_ONE_PER_LINE)
        self.post.setFixedHeight(54)
        self.require_mount = QComboBox()
        self.require_mount.setEditable(True)
        self.require_mount.addItem("")
        for name, spec in drives.items():
            self.require_mount.addItem(name, name)
            self.require_mount.setItemData(self.require_mount.count() - 1, spec.display, Qt.ItemDataRole.ToolTipRole)
        self.check_path = _PathField(convert)
        self.interpreter = QLineEdit()
        self.interpreter.setPlaceholderText("wine, python3, pwsh -File …")
        self.timeout = QDoubleSpinBox()
        self.timeout.setRange(0, 86400)
        self.timeout.setSpecialValueText(T.ED_NONE)
        self.timeout.setSuffix(" s")
        self.restart_on_crash = QCheckBox(T.ED_RESTART_ON_CRASH)
        self.health_port = QSpinBox()
        self.health_port.setRange(0, 65535)
        self.health_port.setSpecialValueText(T.ED_NONE)
        self.health_url = QLineEdit()
        self.health_url.setPlaceholderText("http://127.0.0.1:8000/health")
        self.health_restart = QCheckBox(T.ED_HEALTH_RESTART)

        form.addRow(T.ED_TYPE, self.type)
        form.addRow(T.ED_TARGET, self.target)
        form.addRow(T.ED_ARGS, self.args)
        form.addRow(T.ED_WORKDIR, self.working_dir)
        form.addRow(T.ED_ENV, self.env)
        form.addRow(T.ED_PRE, self.pre)
        form.addRow(T.ED_POST, self.post)
        form.addRow(T.ED_REQUIRE_MOUNT, self.require_mount)
        form.addRow(T.ED_CHECK_PATH, self.check_path)
        form.addRow(T.ED_INTERPRETER, self.interpreter)
        form.addRow(T.ED_TIMEOUT, self.timeout)
        form.addRow("", self.restart_on_crash)
        health_title = QLabel(T.ED_HEALTH_TITLE)
        health_title.setObjectName("FormSection")
        form.addRow(health_title)
        form.addRow(T.ED_HEALTH_PORT, self.health_port)
        form.addRow(T.ED_HEALTH_URL, self.health_url)
        form.addRow("", self.health_restart)

        self._load(raw or {})
        self.enabled.toggled.connect(self.body.setEnabled)
        self.body.setEnabled(self.enabled.isChecked())

    def _load(self, raw: dict[str, Any]) -> None:
        idx = self.type.findData(raw.get("type", "executable"))
        self.type.setCurrentIndex(max(idx, 0))
        self.target.setText(raw.get("target", ""))
        self.args.setText(shlex.join(raw.get("args") or []))
        self.working_dir.setText(raw.get("working_dir") or "")
        self.env.setPlainText("\n".join(f"{k}={v}" for k, v in (raw.get("env") or {}).items()))
        self.pre.setPlainText("\n".join(raw.get("pre_commands") or []))
        self.post.setPlainText("\n".join(raw.get("post_commands") or []))
        self.require_mount.setCurrentText(raw.get("require_mount") or "")
        self.check_path.setText(raw.get("check_path") or "")
        self.interpreter.setText(raw.get("interpreter") or "")
        self.timeout.setValue(float(raw.get("timeout") or 0))
        self.restart_on_crash.setChecked(bool(raw.get("restart_on_crash")))
        health = raw.get("health") or {}
        self.health_port.setValue(int(health.get("port") or 0))
        self.health_url.setText(health.get("url") or "")
        self.health_restart.setChecked(bool(health.get("restart")))

    def to_raw(self) -> dict[str, Any] | None:
        if not self.enabled.isChecked():
            return None
        raw = copy.deepcopy(self.original)

        def put(key: str, value: Any) -> None:
            if value in (None, "", [], {}, 0, 0.0, False):
                raw.pop(key, None)
            else:
                raw[key] = value

        raw["type"] = self.type.currentData()
        raw["target"] = self.target.text()
        try:
            args = shlex.split(self.args.text())
        except ValueError:
            args = self.args.text().split()
        put("args", args)
        put("working_dir", self.working_dir.text())
        env = {}
        for line in _lines(self.env):
            if "=" in line:
                k, v = line.split("=", 1)
                env[k.strip()] = v.strip()
        put("env", env)
        put("pre_commands", _lines(self.pre))
        put("post_commands", _lines(self.post))
        put("require_mount", self.require_mount.currentText().strip())
        put("check_path", self.check_path.text())
        put("interpreter", self.interpreter.text().strip())
        put("timeout", self.timeout.value() or None)
        put("restart_on_crash", self.restart_on_crash.isChecked())
        health = dict(raw.get("health") or {})
        for key, value in (("port", self.health_port.value() or None), ("url", self.health_url.text().strip() or None),
                           ("restart", self.health_restart.isChecked() or None)):
            if value is None:
                health.pop(key, None)
            else:
                health[key] = value
        if self.health_port.value() and "host" not in health:
            health.setdefault("host", "127.0.0.1")
        if not (health.get("port") or health.get("url")):
            health = {}
        put("health", health)
        return raw


class ItemEditorDialog(QDialog):
    """Yeni öğe ekleme / mevcut öğeyi düzenleme penceresi. Sonuç: self.result_raw."""

    def __init__(self, parent: QWidget, raw: dict[str, Any] | None, drives: dict[str, DriveSpec],
                 os_name: str, title: str):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.resize(720, 680)
        self.original = copy.deepcopy(raw) if raw else {}
        self.result_raw: dict[str, Any] | None = None
        self._id_touched = bool(raw and raw.get("id"))
        home = str(Path.home())

        def convert(path: str) -> str:
            alias = to_alias_path(path, drives, os_name)
            if alias == path.replace("\\", "/") and alias.startswith(home.replace("\\", "/")) and os_name == "linux":
                alias = "${HOME}" + alias[len(home):]
            return alias

        lay = QVBoxLayout(self)
        tabs = QTabWidget()
        lay.addWidget(tabs, 1)

        general = QWidget()
        form = QFormLayout(general)
        self.name = QLineEdit(self.original.get("name", ""))
        self.item_id = QLineEdit(self.original.get("id", ""))
        self.item_id.setPlaceholderText(T.ED_ID_HINT)
        self.category = QComboBox()
        for cat in CATEGORIES:
            self.category.addItem(category_label(cat), cat)
        from ..core.models import normalize_category

        self.category.setCurrentIndex(max(self.category.findData(normalize_category(self.original.get("category", "Araç"))), 0))
        self.description = QLineEdit(self.original.get("description", ""))
        self.tags = QLineEdit(", ".join(self.original.get("tags") or []))
        self.tags.setPlaceholderText(T.ED_TAGS_HINT)
        self.icon = _PathField(convert, image=True)
        self.icon.setText(self.original.get("icon") or "")
        self.icon.edit.setPlaceholderText(T.ED_ICON_HINT)
        self.favorite = QCheckBox(T.FAV_ADD)
        self.favorite.setChecked(bool(self.original.get("favorite")))
        self.autostart = QCheckBox(T.ED_AUTOSTART)
        self.autostart.setChecked(bool(self.original.get("autostart")))
        self.os_override = QComboBox()
        for value, label in (("auto", T.ED_OS_AUTO), ("linux", "Linux"), ("windows", "Windows")):
            self.os_override.addItem(label, value)
        self.os_override.setCurrentIndex(max(self.os_override.findData(self.original.get("os_override", "auto")), 0))
        form.addRow(T.ED_NAME, self.name)
        form.addRow(T.ED_ID, self.item_id)
        form.addRow(T.ED_CATEGORY, self.category)
        form.addRow(T.ED_DESCRIPTION, self.description)
        form.addRow(T.ED_TAGS, self.tags)
        form.addRow(T.ED_ICON, self.icon)
        form.addRow(T.ED_OS_OVERRIDE, self.os_override)
        form.addRow("", self.favorite)
        form.addRow("", self.autostart)
        tabs.addTab(general, T.ED_TAB_GENERAL)

        profiles = self.original.get("profiles") or {}
        self.profile_editors: dict[str, ProfileEditor] = {}
        # Aktif OS sekmesi önce gelsin
        for os_key in sorted(("linux", "windows"), key=lambda o: o != os_name):
            raw_profile = profiles.get(os_key)
            if not profiles and os_key == os_name:
                raw_profile = {"type": "executable", "target": ""}
            editor = ProfileEditor(os_key, raw_profile, drives, convert)
            self.profile_editors[os_key] = editor
            tabs.addTab(editor, f"{'🐧' if os_key == 'linux' else '🪟'} {OS_LABELS[os_key]}")

        self.error = QLabel()
        self.error.setObjectName("FormError")
        self.error.setWordWrap(True)
        self.error.hide()
        lay.addWidget(self.error)
        buttons = QDialogButtonBox()
        save = QPushButton(T.ED_SAVE)
        save.setObjectName("Primary")
        save.clicked.connect(self._save)
        cancel = QPushButton(T.DLG_CANCEL)
        cancel.clicked.connect(self.reject)
        buttons.addButton(save, QDialogButtonBox.ButtonRole.AcceptRole)
        buttons.addButton(cancel, QDialogButtonBox.ButtonRole.RejectRole)
        lay.addWidget(buttons)

        self.name.textEdited.connect(self._auto_id)
        self.item_id.textEdited.connect(lambda _t: setattr(self, "_id_touched", True))
        self.name.setFocus()

    def _auto_id(self, text: str) -> None:
        if not self._id_touched:
            self.item_id.setText(slugify(text))

    def build_raw(self) -> dict[str, Any]:
        raw = copy.deepcopy(self.original)

        def put(key: str, value: Any) -> None:
            if value in (None, "", [], False):
                raw.pop(key, None)
            else:
                raw[key] = value

        raw["id"] = self.item_id.text().strip() or slugify(self.name.text())
        raw["name"] = self.name.text().strip()
        raw["category"] = self.category.currentData()
        put("description", self.description.text().strip())
        put("tags", [t.strip() for t in self.tags.text().split(",") if t.strip()])
        put("icon", self.icon.text())
        put("favorite", self.favorite.isChecked())
        put("autostart", self.autostart.isChecked())
        override = self.os_override.currentData()
        put("os_override", None if override == "auto" else override)
        profiles = {k: v for k, v in raw.get("profiles", {}).items() if k.startswith("_")}
        for os_key, editor in self.profile_editors.items():
            p = editor.to_raw()
            if p is not None:
                profiles[os_key] = p
        raw["profiles"] = profiles
        # Sözlükte alan sırası okunaklı kalsın
        order = ["id", "name", "description", "category", "tags", "favorite", "autostart", "os_override", "icon", "profiles"]
        return {k: raw[k] for k in order if k in raw} | {k: v for k, v in raw.items() if k not in order}

    def _save(self) -> None:
        raw = self.build_raw()
        errs = validate(raw, ITEM_SCHEMA, raw.get("id") or "?")
        if errs:
            self.error.setText("⚠ " + "\n⚠ ".join(str(e) for e in errs[:6]))
            self.error.show()
            return
        self.result_raw = raw
        self.accept()
