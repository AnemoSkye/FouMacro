"""The status drawer: what is going on, at the edge of the window, whichever page is open. Closed until you want it."""
from __future__ import annotations

import collections
import time

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QHBoxLayout, QScrollArea, QVBoxLayout, QWidget

from ..alerts.biomes import pretty
from . import theme
from .jobs import timer_text
from .status import state_pill
from .widgets import Lines, Meter, Pill, ago, button, label

WIDTH = 292


class Drawer(QWidget):
    def __init__(self, app, go, close):
        super().__init__()
        self.app = app
        self.setObjectName("drawer")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        self.setFixedWidth(WIDTH)
        self.news: collections.deque = collections.deque(maxlen=12)     # [(wall time, words)]
        whole = QVBoxLayout(self)
        whole.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        inner = QWidget()
        scroll.setWidget(inner)
        whole.addWidget(scroll)
        self.box = QVBoxLayout(inner)
        self.box.setContentsMargins(18, 16, 18, 16)
        self.box.setSpacing(6)
        top = QHBoxLayout()
        self.pill = Pill()
        top.addWidget(self.pill)
        top.addStretch(1)
        top.addWidget(button("Close", close, "quiet"))
        self.box.addLayout(top)
        self.step = label("", wrap=True, bold=True)
        self.more = label("", "dim", 9.75, wrap=True)
        self.box.addWidget(self.step)
        self.box.addWidget(self.more)
        self.meter = Meter()
        self.box.addSpacing(4)
        self.box.addWidget(self.meter)
        self.next, self.timers, self.events = (self._part(t) for t in ("Coming up", "Items", "What just happened"))
        self.box.addStretch(1)
        for kind in ("biome", "item", "incident", "connection", "merchant"):
            app.bus.on(kind, self._note)

    def _part(self, title: str) -> Lines:
        self.box.addSpacing(16)
        self.box.addWidget(label(title, bold=True))
        rows = Lines(5)
        self.box.addLayout(rows)
        return rows

    def _note(self, kind: str, d: dict) -> None:
        """From any thread: only words are kept, the window draws them on its next look."""
        text = {
            "biome": lambda: f"{pretty(d['name'])} started" if d.get("running") else "",
            "item": lambda: f"{d['name']} {'worked' if d['outcome'] == 'used' else 'did nothing'}",
            "incident": lambda: f"{d['item'].title} got stuck. {d['item'].words}",
            "connection": lambda: {"lost": "Disconnected", "back": "Back in your server", "failed": "Could not get back in"}[d["what"]],
            "merchant": lambda: f"{d['name']} is here" if d.get("running") else "",
        }[kind]()
        if text:
            self.news.appendleft((self.app.clock.wall(), text))

    def refresh(self) -> None:
        app, e = self.app, self.app.engine
        now = app.clock.now()
        self.pill.show_state(*state_pill(app))
        self.step.setText(e.phase if e.machine.active and e.phase else "Nothing is running")
        self.more.setText(e.step_name if e.machine.active else e.machine.why)
        self.more.setVisible(bool(self.more.text()))
        dog = e.watchdog
        part = dog.left_s / max(1.0, dog.timeout_s) if dog.armed else 0
        self.meter.show_part(part, theme.BAD if part < 0.25 else theme.WARN if part < 0.5 else theme.GOOD)
        self.next.show_rows([(t.title, "next" if t.due <= now else ago(t.due - now)) for t in e.queue.waiting()[:4]], "Nothing in line")
        tools = [t for t, s in (("Strange Controller", "items.sc_enabled"), ("Biome Randomizer", "items.br_enabled"))
                 if app.cfg.get("items.sc_br_enabled") and app.cfg.get(s)] + (["Biome Selector"] if app.cfg.get("items.selector_enabled") else [])
        self.timers.show_rows([(t, *timer_text(app, t)) for t in tools], "No item job is on")
        self.events.show_rows([(text, time.strftime("%H:%M", time.localtime(t))) for t, text in list(self.news)[:7]], "Nothing yet")
