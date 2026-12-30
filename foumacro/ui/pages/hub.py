"""A page with a bar of tabs on top. Each tab is only made when it is first opened."""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QHBoxLayout, QStackedWidget, QVBoxLayout, QWidget

from ..widgets import NavButton


@dataclass(frozen=True)
class Tab:
    key: str
    title: str
    make: Callable[[], QWidget]
    switch: str = ""            # shows a dot while this setting is on


class Hub(QWidget):
    def __init__(self, cfg, name: str, tabs: list[Tab], go):
        super().__init__()
        self.cfg, self.tabs, self.current = cfg, {t.key: t for t in tabs}, ""
        self.made: dict[str, QWidget] = {}
        box = QVBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(0)
        bar = QWidget()
        bar.setObjectName("subnav")
        bar.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        row = QHBoxLayout(bar)
        row.setContentsMargins(20, 0, 20, 0)
        row.setSpacing(2)
        self.buttons = {}
        for t in tabs:
            b = NavButton(t.title, lambda k=t.key: go(f"{name}/{k}"), "tab")
            self.buttons[t.key] = b
            row.addWidget(b)
        row.addStretch(1)
        box.addWidget(bar)
        self.stack = QStackedWidget()
        box.addWidget(self.stack, 1)

    def make(self, key: str) -> QWidget:
        if key not in self.made:
            self.made[key] = self.tabs[key].make()
            self.made[key].heading.hide()               # the tab above it already says so
            self.stack.addWidget(self.made[key])
        return self.made[key]

    def open(self, key: str = "") -> str:
        """Show a tab, or the one that was open last."""
        key = key if key in self.tabs else self.current or next(iter(self.tabs))
        self.stack.setCurrentWidget(self.make(key))
        self.current = key
        for k, b in self.buttons.items():
            b.setChecked(k == key)
        return key

    @property
    def page(self) -> QWidget | None:
        return self.made.get(self.current)

    def show_dots(self) -> None:
        for k, t in self.tabs.items():
            self.buttons[k].show_dot(bool(t.switch and self.cfg.get(t.switch)))

    def refresh(self) -> None:
        self.show_dots()
        if hasattr(self.page, "refresh"):
            self.page.refresh()

    def on_event(self, kind: str, data: dict) -> None:
        for p in self.made.values():
            if hasattr(p, "on_event"):
                p.on_event(kind, data)
