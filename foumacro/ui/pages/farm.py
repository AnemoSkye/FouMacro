"""Farming and items: every job in one list with its switch, and the settings of the one you picked beside it."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QHBoxLayout, QLineEdit, QScrollArea, QStackedWidget, QVBoxLayout, QWidget

from ..jobs import BY_KEY
from ..status import forget_missing
from ..widgets import MenuRow, button, label
from .job import JobPage

GROUPS = [
    ("Everyday", ("afk", "roll", "fishing", "flarg", "walks")),
    ("Biomes and auras", ("sc_br", "selector", "potions", "chalice", "aura", "clips")),
    ("Shops and quests", ("merchants", "crafting", "fischl", "quests", "memory", "eden")),
]


class Farm(QWidget):
    def __init__(self, app, go, mute):
        super().__init__()
        self.app, self.go, self.mute, self.current = app, go, mute, ""
        self.tabs = {k: BY_KEY[k] for _, keys in GROUPS for k in keys}
        self.made: dict[str, QWidget] = {}
        whole = QHBoxLayout(self)
        whole.setContentsMargins(0, 0, 0, 0)
        whole.setSpacing(0)
        side = QWidget()
        side.setObjectName("jobs")
        side.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        side.setFixedWidth(238)
        box = QVBoxLayout(side)
        box.setContentsMargins(12, 14, 12, 8)
        box.setSpacing(6)
        self.find = QLineEdit()
        self.find.setPlaceholderText("Filter jobs")
        self.find.setClearButtonEnabled(True)
        self.find.setAccessibleName("Filter jobs")
        self.find.textChanged.connect(self._filter)
        box.addWidget(self.find)
        inner = QWidget()
        rows = QVBoxLayout(inner)
        rows.setContentsMargins(0, 0, 0, 0)
        rows.setSpacing(1)
        self.rows: dict[str, MenuRow] = {}
        self.heads = []
        for head, keys in GROUPS:
            title = label(head, "faint", 9.5)
            title.setContentsMargins(10, 9, 0, 3)
            rows.addWidget(title)
            self.heads.append((title, keys))
            for j in (BY_KEY[k] for k in keys):
                row = MenuRow(j.title, lambda k=j.key: go(f"farm/{k}"), j.switch, lambda on, s=j.switch: self._switch(s, on))
                if j.part:
                    row.layout().setContentsMargins(14, 0, 8, 0)
                row.setProperty("tip", f"{j.what}" + (" The switch turns it on or off, the name opens its settings." if j.switch else ""))
                self.rows[j.key] = row
                rows.addWidget(row)
        self.none = label("No job goes by that name", "faint", wrap=True)
        self.none.setContentsMargins(10, 8, 0, 0)
        self.none.hide()
        rows.addWidget(self.none)
        rows.addStretch(1)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        scroll.setWidget(inner)
        box.addWidget(scroll, 1)
        self.off = button("Turn everything off", self._all_off, "quiet")
        box.addWidget(self.off, 0, Qt.AlignmentFlag.AlignLeft)
        whole.addWidget(side)
        self.stack = QStackedWidget()
        whole.addWidget(self.stack, 1)

    def make(self, key: str) -> QWidget:
        if key not in self.made:
            self.made[key] = JobPage(self.app, self.tabs[key], self.go, self.mute)
            self.stack.addWidget(self.made[key])
        return self.made[key]

    def open(self, key: str = "") -> str:
        key = key if key in self.tabs else self.current or "fishing"
        self.stack.setCurrentWidget(self.make(key))
        self.current = key
        for k, row in self.rows.items():
            row.setChecked(k == key)
        return key

    @property
    def page(self) -> QWidget | None:
        return self.made.get(self.current)

    def _filter(self, text: str) -> None:
        words = text.lower().split()
        for title, keys in self.heads:
            seen = 0
            for k in keys:
                j = self.tabs[k]
                hit = all(w in f"{j.title} {j.what}".lower() for w in words)
                self.rows[k].setVisible(hit)
                seen += hit
            title.setVisible(bool(seen))
        self.none.setVisible(all(r.isHidden() for r in self.rows.values()))

    def _switch(self, key: str, on: bool) -> None:
        self.app.cfg.set(key, on)
        forget_missing()
        self.refresh()

    def _all_off(self) -> None:
        self.app.cfg.update({j.switch: False for j in self.tabs.values() if j.switch})
        forget_missing()
        self.refresh()

    def refresh(self) -> None:
        for row in self.rows.values():
            if row.switch_key:
                row.show_on(bool(self.app.cfg.get(row.switch_key)))
        if self.page is not None:
            self.page.refresh()
