"""One thing at a time: before a run, a list of what to get ready. During a run, what is happening."""
from __future__ import annotations

from PySide6.QtWidgets import QHBoxLayout, QVBoxLayout, QWidget

from ...core.config import PRESETS
from ...routines.items import SELECTOR, TOOLS
from .. import theme
from ..status import checks, forget_missing
from ..jobs import timer_text
from ..widgets import BiomeStrip, Choice, Lines, Mark, Meter, Page, Section, ago, button, clear, label

SCREEN_WORDS = {"closed": "not open", "loading": "loading", "title": "on the title screen", "in_game": "in the game",
                "disconnected": "disconnected"}
CHOICES = [("Idle", "Just keep me in the game", "Stops Roblox from disconnecting you, and tells you about biomes and merchants."),
           ("Fishing", "Fish for me", "All of that, plus catching fish and selling them, all night if you like."),
           ("Eden", "Look out for Eden", "Keeps you in the game, and tells you the moment Eden shows up.")]


class Home(Page):
    def __init__(self, app, go=lambda where: None):
        super().__init__()
        self.app, self.go = app, go
        self.box.setSpacing(18)

        # ---- before a run
        self.before = QWidget()
        box = QVBoxLayout(self.before)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(18)
        pick = Section("What would you like it to do?")
        row = QHBoxLayout()
        self.choices = {}
        for key, title, about in CHOICES:
            c = Choice(title, about, lambda k=key: self._choose(k))
            self.choices[key] = c
            row.addWidget(c, 1)
        row.setSpacing(12)
        pick.add(row, 8)
        pick.add(label("Want something else as well? Open Farming and items on the left, and flip the switches you like.", "dim"), 10)
        box.addWidget(pick)
        self.ready_section = Section("Before you start")
        self.list = QVBoxLayout()
        self.list.setSpacing(3)
        self.ready_section.add(self.list, 8)
        box.addWidget(self.ready_section)
        self.add(self.before)

        # ---- during a run
        self.during = QWidget()
        two = QHBoxLayout(self.during)
        two.setContentsMargins(0, 0, 0, 0)
        two.setSpacing(18)
        now = Section("So far")
        self.sums = QVBoxLayout()
        self.sums.setSpacing(7)
        now.add(self.sums, 8)
        self.watch = label("", "dim", 9.75, wrap=True)
        self.meter = Meter()
        now.add(self.meter, 16)
        now.add(self.watch, 6)
        now.box.addStretch(1)
        two.addWidget(now, 1)
        nxt = Section("Coming up")
        self.queue = QVBoxLayout()
        self.queue.setSpacing(7)
        nxt.add(self.queue, 8)
        nxt.box.addStretch(1)
        two.addWidget(nxt, 1)
        self.add(self.during)
        self.during.hide()
        self.timers_section = Section("Items")
        self.timers = Lines()
        self.timers_section.add(self.timers, 6)
        self.add(self.timers_section)

        # ---- always
        past = Section("The last 3 hours")
        self.strip = BiomeStrip()
        past.add(self.strip, 8)
        self.add(past)
        self.facts = label("", "faint", 9.75, wrap=True)
        self.add(self.facts)
        self.end()
        self._shown = self._queued = self._sums = None
        self.refresh()

    def _choose(self, name: str) -> None:
        self.app.cfg.update(PRESETS[name])
        forget_missing()
        self.refresh()

    # ---------------------------------------------------------------- live
    def refresh(self) -> None:
        app, e = self.app, self.app.engine
        running = e.machine.active
        if self.during.isHidden() == running:
            self.during.setVisible(running)
            self.before.setVisible(not running)
        now, wall, w = app.clock.now(), app.clock.wall(), e.world
        if running:
            self._run(now)
        else:
            for name, c in self.choices.items():
                c.setChecked(all(app.cfg.get(k) == v for k, v in PRESETS[name].items()))
            self._checks()
        rows = app.stats.recent_biomes(self.strip.hours * 3600)
        if w.biome and (not rows or rows[-1][1] != w.biome):
            rows = rows + [(w.biome_wall, w.biome)]
        self.strip.show_rows(rows, wall)
        tools = [t for t, (switch, *_) in TOOLS.items() if app.cfg.get(switch)] if app.cfg.get("items.sc_br_enabled") else []
        if app.cfg.get("items.selector_enabled"):
            tools.append(SELECTOR)
        self.timers_section.setVisible(bool(tools))
        self.timers.show_rows([(t, *timer_text(app, t)) for t in tools])
        snap = app.detector.last
        size = f" ({snap.window.size[0]} x {snap.window.size[1]})" if snap.window and not snap.window.minimized else ""
        sent = app.sender.sent
        self.facts.setText(f"Roblox is {SCREEN_WORDS[snap.screen]}{size}."
                           + (f" {sent} Discord message{'s' if sent != 1 else ''} sent." if sent else "")
                           + (f" The last one didn't get through: {app.sender.last_error}." if app.sender.last_error else ""))

    def _checks(self) -> None:
        rows = checks(self.app)
        if rows == self._shown:
            return
        self._shown = rows
        clear(self.list)
        for c in rows:
            line = QWidget()
            box = QHBoxLayout(line)
            box.setContentsMargins(0, 7, 0, 7)
            box.setSpacing(13)
            box.addWidget(Mark("done" if c.ok else "todo" if c.ok is None or c.key in ("roblox", "jobs", "screen") else "look"))
            words = QVBoxLayout()
            words.setSpacing(1)
            words.addWidget(label(c.title + (" (optional)" if c.ok is None else ""), "dim" if c.ok else "", wrap=True))
            if c.help:
                words.addWidget(label(c.help, "dim", 9.75, wrap=True))
            box.addLayout(words, 1)
            if c.button:
                box.addWidget(button(c.button, lambda where=c.page: self.go(where)))
            self.list.addWidget(line)

    def _run(self, now: float) -> None:
        app, e = self.app, self.app.engine
        t = app.stats.totals("Last run")
        sums = [("Running for", ago(now - e.started_at)), ("Biomes seen", f"{int(sum(t['biome'].values())):,}")]
        sums += [(name, f"{int(t['count'][name]):,}") for name in ("Fish caught", "Sells", "Merchant items bought", "Reconnects")
                 if t["count"][name]]
        if sums != self._sums:
            self._sums = sums
            clear(self.sums)
            for name, value in sums:
                line = QHBoxLayout()
                line.addWidget(label(name, "dim"), 1)
                line.addWidget(label(value))
                self.sums.addLayout(line)
        dog = e.watchdog
        if dog.armed and app.cfg.get("watchdog.enabled"):
            part = dog.left_s / max(1.0, dog.timeout_s)
            self.meter.show_part(part, theme.BAD if part < 0.25 else theme.WARN if part < 0.5 else theme.GOOD)
            self.watch.setText(f"If the game freezes, FouMacro steps in after {dog.left_s:.0f} s")
        else:
            self.meter.show_part(0, theme.GOOD)
            self.watch.setText("FouMacro keeps an eye out for freezes while a job runs" if app.cfg.get("watchdog.enabled") else
                               "Getting unstuck is turned off under Diagnostics")
        rows = [(t.title, "next" if t.due <= now else f"in {ago(t.due - now)}", t.attempts) for t in e.queue.waiting()[:5]]
        if rows != self._queued:
            self._queued = rows
            clear(self.queue)
            if not rows:
                self.queue.addWidget(label("Nothing in line right now. Jobs show up here before their turn.", "dim", wrap=True))
            for title, when, tries in rows:
                line = QHBoxLayout()
                line.addWidget(label(title, wrap=True), 1)
                line.addWidget(label(when + (", trying again" if tries else ""), "dim"))
                self.queue.addLayout(line)
