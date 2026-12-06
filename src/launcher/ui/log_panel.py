"""Uygulama içi canlı log paneli (öğe bazlı filtreli)."""

from __future__ import annotations

import html
import re
from collections import deque
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import Signal
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QHBoxLayout,
    QLabel,
    QFileDialog,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from .. import strings as T
from ..core.runner import SYSTEM_LOG_ID
from ..core.textutil import ansi_to_html, has_ansi, strip_ansi

_COLORS = {
    "stdout": "#c9cfdb",
    "stderr": "#ff8a80",
    "info": "#7cb8ff",
    "error": "#ff6b6b",
    "system": "#f5c451",
}
_ALL = "__all__"


class LogPanel(QWidget):
    open_log_file = Signal()
    open_log_dir = Signal()
    command_entered = Signal(str, str)   # öğe, komut (sunucu konsolu)
    filter_changed = Signal()

    def __init__(self, max_lines: int = 5000):
        super().__init__()
        self.setObjectName("LogPanel")
        self.max_lines = max_lines
        self._lines: deque[tuple[str, str, str, str]] = deque(maxlen=max_lines * 4)
        self._names: dict[str, str] = {SYSTEM_LOG_ID: T.LOG_SYSTEM}

        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 6, 10, 6)
        layout.setSpacing(4)

        bar = QHBoxLayout()
        title = QLabel(T.LOG_TITLE)
        title.setObjectName("LogTitle")
        bar.addWidget(title)
        self.filter = QComboBox()
        self.filter.addItem(T.LOG_ALL, _ALL)
        self.filter.addItem(T.LOG_SYSTEM, SYSTEM_LOG_ID)
        self.filter.currentIndexChanged.connect(self._rerender)
        bar.addWidget(self.filter)
        self.search = QLineEdit()
        self.search.setObjectName("LogSearch")
        self.search.setPlaceholderText(T.LOG_SEARCH)
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(lambda _t: self._rerender())
        bar.addWidget(self.search)
        bar.addStretch(1)
        self.autoscroll = QCheckBox(T.LOG_AUTOSCROLL)
        self.autoscroll.setChecked(True)
        bar.addWidget(self.autoscroll)
        clear = QPushButton(T.LOG_CLEAR)
        clear.clicked.connect(self.clear)
        bar.addWidget(clear)
        export = QPushButton(T.LOG_EXPORT)
        export.clicked.connect(self.export)
        bar.addWidget(export)
        f = QPushButton(T.LOG_OPEN_FILE)
        f.clicked.connect(self.open_log_file.emit)
        bar.addWidget(f)
        d = QPushButton(T.LOG_OPEN_DIR)
        d.clicked.connect(self.open_log_dir.emit)
        bar.addWidget(d)
        layout.addLayout(bar)

        self.view = QPlainTextEdit()
        self.view.setObjectName("LogView")
        self.view.setReadOnly(True)
        self.view.setMaximumBlockCount(max_lines)
        self.view.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        mono = QFont()
        mono.setFamilies(["Hack", "JetBrains Mono", "Ubuntu Sans Mono", "Cascadia Mono", "Consolas", "DejaVu Sans Mono"])
        mono.setStyleHint(QFont.StyleHint.Monospace)
        mono.setPointSizeF(9.5)
        self.view.setFont(mono)
        layout.addWidget(self.view, 1)

        # Sunucu konsolu: etkileşimli (stdin açık) bir öğe seçiliyken komut gönderilir
        self.console_row = QWidget()
        crow = QHBoxLayout(self.console_row)
        crow.setContentsMargins(0, 0, 0, 0)
        self.console = QLineEdit()
        self.console.setObjectName("ConsoleInput")
        self.console.setPlaceholderText(T.CONSOLE_PLACEHOLDER)
        self.console.returnPressed.connect(self._send_console)
        self.console.setFont(mono)
        send = QPushButton(T.CONSOLE_SEND)
        send.clicked.connect(self._send_console)
        crow.addWidget(self.console, 1)
        crow.addWidget(send)
        self.console_row.hide()
        layout.addWidget(self.console_row)
        self.filter.currentIndexChanged.connect(lambda _i: self.filter_changed.emit())

    # ------------------------------------------------------------------ #
    def set_items(self, names: dict[str, str]) -> None:
        """Filtre listesini günceller (yapılandırma yeniden yüklenince)."""
        self._names = {SYSTEM_LOG_ID: T.LOG_SYSTEM, **names}
        current = self.filter.currentData()
        self.filter.blockSignals(True)
        self.filter.clear()
        self.filter.addItem(T.LOG_ALL, _ALL)
        self.filter.addItem(T.LOG_SYSTEM, SYSTEM_LOG_ID)
        for item_id, name in names.items():
            self.filter.addItem(name, item_id)
        idx = self.filter.findData(current)
        self.filter.setCurrentIndex(max(idx, 0))
        self.filter.blockSignals(False)

    def show_item(self, item_id: str) -> None:
        idx = self.filter.findData(item_id)
        if idx >= 0:
            self.filter.setCurrentIndex(idx)

    def append(self, item_id: str, stream: str, text: str) -> None:
        ts = datetime.now().strftime("%H:%M:%S")
        entry = (ts, item_id, stream, text)
        self._lines.append(entry)
        current = self.filter.currentData()
        if current in (_ALL, item_id) and self._matches(entry):
            self._write(entry, show_source=current == _ALL)

    def clear(self) -> None:
        current = self.filter.currentData()
        if current == _ALL:
            self._lines.clear()
        else:
            self._lines = deque((e for e in self._lines if e[1] != current), maxlen=self._lines.maxlen)
        self.view.clear()

    def current_item(self) -> str | None:
        data = self.filter.currentData()
        return None if data in (_ALL, SYSTEM_LOG_ID) else data

    def set_console_enabled(self, on: bool) -> None:
        self.console_row.setVisible(on)

    def _send_console(self) -> None:
        text = self.console.text().strip()
        item_id = self.current_item()
        if text and item_id:
            self.command_entered.emit(item_id, text)
            self.console.clear()

    def export(self) -> None:
        """Görünen (filtrelenmiş) log satırlarını düz metin dosyasına kaydeder."""
        name = self.filter.currentText().replace("/", "-").replace(" ", "_")
        default = str(Path.home() / f"launcher-log-{name}-{datetime.now().strftime('%Y%m%d-%H%M')}.txt")
        path, _f = QFileDialog.getSaveFileName(self, T.LOG_EXPORT, default, "Text (*.txt *.log)")
        if not path:
            return
        current = self.filter.currentData()
        lines = [f"{ts} [{self._names.get(item_id, item_id)}] [{stream}] {strip_ansi(text)}"
                 for ts, item_id, stream, text in self._lines
                 if current in (_ALL, item_id) and self._matches((ts, item_id, stream, text))]
        try:
            Path(path).write_text("\n".join(lines) + "\n", encoding="utf-8")
        except OSError as exc:
            QMessageBox.warning(self, T.LOG_EXPORT, str(exc))

    # ------------------------------------------------------------------ #
    def _write(self, entry: tuple[str, str, str, str], show_source: bool) -> None:
        ts, item_id, stream, text = entry
        color = self.palette().text().color().name() if stream == "stdout" else _COLORS.get(stream, _COLORS["stdout"])
        source = ""
        if show_source:
            source = f'<span style="color:#7d8598">[{html.escape(self._names.get(item_id, item_id))}]</span> '
        tag = {"stderr": T.LOG_ERR_TAG, "error": T.LOG_ERROR_TAG, "info": ""}.get(stream, "")
        # ANSI renk kodlarını (ör. sunucu çıktıları) HTML'e çevir; yoksa düz kaçış
        body = html.escape(tag) + (ansi_to_html(text) if has_ansi(text) else html.escape(text))
        query = self.search.text().strip()
        if query and not has_ansi(text):  # arama sonucunu vurgula (renkli satırlarda HTML etiketleri bozulmasın)
            body = re.sub(f"({re.escape(html.escape(query))})", r'<span style="background:#5b4bd6;color:#fff">\1</span>',
                          body, flags=re.IGNORECASE)
        line = (
            f'<span style="color:#5d6476">{ts}</span> {source}'
            f'<span style="color:{color}; white-space:pre">{body}</span>'
        )
        bar = self.view.verticalScrollBar()
        at_bottom = bar.value() >= bar.maximum() - 4
        self.view.appendHtml(line)
        if self.autoscroll.isChecked() and at_bottom:
            bar.setValue(bar.maximum())

    def _matches(self, entry: tuple[str, str, str, str]) -> bool:
        query = self.search.text().strip().lower()
        return not query or query in strip_ansi(entry[3]).lower() or query in self._names.get(entry[1], "").lower()

    def _rerender(self) -> None:
        current = self.filter.currentData()
        self.view.clear()
        for entry in self._lines:
            if current in (_ALL, entry[1]) and self._matches(entry):
                self._write(entry, show_source=current == _ALL)
        self.view.verticalScrollBar().setValue(self.view.verticalScrollBar().maximum())
