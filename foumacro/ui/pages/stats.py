"""What happened, over a time you pick."""
from __future__ import annotations

from PySide6.QtCore import QRectF
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import QGridLayout, QHBoxLayout, QWidget

from ...alerts.biomes import SHOWN, hexcolour, known, pretty
from ...core.stats import VIEWS
from .. import theme
from ..widgets import Page, Section, Tabs, ago, clear, label


class Bar(QWidget):
    def __init__(self, part: float, colour: str):
        super().__init__()
        self.part, self.colour = part, colour
        self.setFixedHeight(16)

    def paintEvent(self, _) -> None:
        p = QPainter(self)
        p.fillRect(QRectF(0, 6, self.width(), 4), QColor(theme.FIELD))
        p.fillRect(QRectF(0, 6, max(2.0, self.width() * self.part), 4), QColor(self.colour))


class Stats(Page):
    def __init__(self, app):
        super().__init__("Stats", "What happened while FouMacro was running.")
        self.app = app
        self.tabs = Tabs(VIEWS)
        self.tabs.changed.connect(lambda _: self.refresh(force=True))
        self.add(self.tabs)
        two = QHBoxLayout()
        two.setSpacing(36)
        self.biomes, self.counts = Section("Biomes"), Section("What got done")
        self.bgrid, self.cgrid = QGridLayout(), QGridLayout()
        for g in (self.bgrid, self.cgrid):
            g.setContentsMargins(0, 10, 0, 0)
            g.setVerticalSpacing(7)
        self.bgrid.setHorizontalSpacing(12)
        self.bgrid.setColumnStretch(1, 1)
        self.cgrid.setColumnStretch(0, 1)
        self.biomes.add(self.bgrid)
        self.unseen = label("", "faint", wrap=True)
        self.biomes.add(self.unseen, 12)
        self.biomes.box.addStretch(1)
        self.counts.add(self.cgrid)
        self.counts.box.addStretch(1)
        two.addWidget(self.biomes, 1)
        two.addWidget(self.counts, 1)
        self.add(two)
        self.end()
        self._last = None
        self.refresh(force=True)

    def refresh(self, force: bool = False) -> None:
        s, view = self.app.stats, self.tabs.current
        t, ran = s.totals(view), s.running_s(view)
        now = (view, t, int(ran // 60))
        if not force and now == self._last:
            return
        self._last = now
        clear(self.bgrid)
        clear(self.cgrid)
        seen = {}
        for name, n in t["biome"].items():
            seen[known(name)] = seen.get(known(name), 0) + n
        top = max(seen.values(), default=1)
        for i, (name, n) in enumerate(sorted(seen.items(), key=lambda q: -q[1])):
            self.bgrid.addWidget(label(pretty(name)), i, 0)
            self.bgrid.addWidget(Bar(n / top, hexcolour(name)), i, 1)
            self.bgrid.addWidget(label(f"{int(n):,}"), i, 2)
        if not seen:
            self.bgrid.addWidget(label("Nothing yet in this period", "faint"), 0, 0)
        missing = [pretty(n) for n in SHOWN if n not in seen and n != "NORMAL"]
        self.unseen.setText(f"Not seen yet: {', '.join(missing)}" if seen and missing else "")
        hours = max(ran / 3600, 1 / 60)
        rows = [("Running time", ago(ran) if ran else "None yet")]
        for name, n in sorted(t["count"].items(), key=lambda q: q[0]):
            rows.append((name, f"{int(n):,}" + (f"  ({n / hours:,.0f} an hour)" if name == "Fish caught" else "")))
        rows += [(f"{name} seen", f"{int(n):,}") for name, n in sorted(t["merchant"].items())]
        for i, (name, n) in enumerate(rows):
            self.cgrid.addWidget(label(name, "dim"), i, 0)
            self.cgrid.addWidget(label(n), i, 1)
