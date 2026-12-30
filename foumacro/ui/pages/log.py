"""What it did, line by line."""
from __future__ import annotations

import html
import time
from pathlib import Path

from PySide6.QtWidgets import QFileDialog, QHBoxLayout, QLineEdit, QTextEdit, QVBoxLayout, QWidget

from .. import theme
from ..widgets import Combo, button, label

RANK = {"debug": 0, "info": 1, "warning": 2, "error": 3, "critical": 3}
TINT = {"warning": theme.WARN, "error": theme.BAD, "critical": theme.BAD}


class Log(QWidget):
    def __init__(self, app):
        super().__init__()
        self.setObjectName("page")
        self.app, self.seq = app, 0
        box = QVBoxLayout(self)
        box.setContentsMargins(32, 26, 32, 24)
        box.setSpacing(12)
        self.heading = label("Log", size=theme.TITLE, bold=True)
        box.addWidget(self.heading)
        box.addWidget(label("Everything FouMacro did, newest at the bottom. Yellow is worth a look, red means something went wrong.",
                            "dim", wrap=True))
        bar = QHBoxLayout()
        self.level = Combo([(1, "Everything"), (2, "Yellow and red"), (3, "Red only")], 1)
        self.level.setMinimumWidth(170)
        self.level.currentIndexChanged.connect(lambda _: self._again())
        self.find = QLineEdit()
        self.find.setPlaceholderText("Search")
        self.find.textChanged.connect(lambda _: self._again())
        bar.addWidget(self.level)
        bar.addWidget(self.find, 1)
        bar.addWidget(button("Save as file", self._export))
        bar.addWidget(button("Clear", self._clear, "quiet"))
        box.addLayout(bar)
        self.view = QTextEdit()
        self.view.setReadOnly(True)
        self.view.document().setMaximumBlockCount(2000)
        box.addWidget(self.view, 1)
        self.said = label("", "dim")
        box.addWidget(self.said)
        self.refresh()

    def _fits(self, e) -> bool:
        return RANK.get(e.level, 1) >= self.level.currentData() and self.find.text().lower() in f"{e.area} {e.text}".lower()

    def _again(self) -> None:
        self.view.clear()
        self.seq = 0
        self.refresh()

    def refresh(self) -> None:
        self.seq, new = self.app.logs.since(self.seq)
        bar = self.view.verticalScrollBar()
        down = bar.value() >= bar.maximum() - 4
        for e in new:
            if self._fits(e):
                self.view.append(f'<span style="color:{theme.FAINT}">{time.strftime("%H:%M:%S", time.localtime(e.ts))}&nbsp;&nbsp;'
                                 f'{html.escape(e.area)}</span>&nbsp;&nbsp;'
                                 f'<span style="color:{TINT.get(e.level, theme.TEXT)}">{html.escape(e.text)}</span>')
        if new and down:
            bar.setValue(bar.maximum())

    def _export(self) -> None:
        name = time.strftime("foumacro_log_%Y%m%d_%H%M.txt")
        path, _ = QFileDialog.getSaveFileName(self, "Save log", str(Path.home() / name), "Text (*.txt)")
        if path:
            try:
                self.said.setText(f"{self.app.logs.export(Path(path))} lines saved to {path}")
            except OSError as e:
                self.said.setText(f"Not saved: {e}")

    def _clear(self) -> None:
        self.app.logs.clear()
        self.view.clear()
