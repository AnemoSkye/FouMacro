"""One thing at a time: before a run, what still has to be done. During a run, what is happening."""
from __future__ import annotations

import time

from PySide6.QtWidgets import QHBoxLayout, QVBoxLayout, QWidget

from ...core.config import PRESETS
from ...routines.items import SELECTOR, TOOLS
from .. import theme
from ..jobs import timer_text
from ..status import checks, forget_missing
from ..widgets import BiomeStrip, Choice, Lines, Meter, Page, Section, ago, button, clear, label

CHOICES = [("Idle", "Just keep me in the game", "Stops Roblox from disconnecting you, and tells you about biomes and merchants."),
           ("Fishing", "Fish for me", "All of that, plus catching fish and selling them."),
           ("Eden", "Look out for Eden", "Keeps you in the game, and tells you the moment Eden shows up.")]


class Home(Page):
    def __init__(self, app, go=lambda where: None, news=None):
        super().__init__()
        self.app, self.go, self.news = app, go, news

        # ---- before a run
        self.before = QWidget()
        box = QVBoxLayout(self.before)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(32)
        pick = Section("What should it do?")
        row = QHBoxLayout()
        row.setSpacing(12)
        self.choices = {}
        for key, title, about in CHOICES:
            c = Choice(title, about, lambda k=key: self._choose(k))
            self.choices[key] = c
            row.addWidget(c, 1)
        pick.add(row, 8)
        more = QHBoxLayout()
        more.addWidget(button("Choose from all tasks", lambda: self.go("farm"), "link"))
        more.addStretch(1)
        pick.add(more, 8)
        box.addWidget(pick)
        self.ready_section = Section("Before you start")
        self.list = QVBoxLayout()
        self.list.setSpacing(0)
        self.ready_section.add(self.list, 4)
        box.addWidget(self.ready_section)
        self.add(self.before)

        # ---- during a run
        self.during = QWidget()
        two = QHBoxLayout(self.during)
        two.setContentsMargins(0, 0, 0, 0)
        two.setSpacing(48)
        now, nxt = Section("This run"), Section("Up next")
        self.sums, self.queue = Lines(), Lines()
        now.add(self.sums, 8)
        self.meter = Meter()
        self.watch = label("", "faint", theme.SMALL, wrap=True)
        now.add(self.meter, 14)
        now.add(self.watch, 5)
        nxt.add(self.queue, 8)
        for s in (now, nxt):
            s.box.addStretch(1)
            two.addWidget(s, 1)
        self.add(self.during)
        self.during.hide()

        # ---- always
        self.timers_section = Section("Item timers")
        self.timers = Lines()
        self.timers_section.add(self.timers, 8)
        self.past = Section("Biomes in the last 3 hours")
        self.strip = BiomeStrip()
        self.past.add(self.strip, 8)
        self.news_section = Section("Just now")
        self.events = Lines()
        self.news_section.add(self.events, 8)
        pair = QHBoxLayout()
        pair.setSpacing(48)
        for s in (self.news_section, self.timers_section):
            s.box.addStretch(1)
            pair.addWidget(s, 1)
        self.add(self.past)
        self.add(pair)
        self.trouble = self.add(label("", "warn", wrap=True))
        self.end()
        self._shown = None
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
        wall, w = app.clock.wall(), e.world
        if running:
            self._run(app.clock.now())
        else:
            for name, c in self.choices.items():
                c.setChecked(all(app.cfg.get(k) == v for k, v in PRESETS[name].items()))
            self._checks()
        rows = app.stats.recent_biomes(self.strip.hours * 3600)
        if w.biome and (not rows or rows[-1][1] != w.biome):
            rows = rows + [(w.biome_wall, w.biome)]
        self.past.setVisible(bool(rows))
        self.strip.show_rows(rows, wall)
        tools = [t for t, (switch, *_) in TOOLS.items() if app.cfg.get(switch)] if app.cfg.get("items.sc_br_enabled") else []
        if app.cfg.get("items.selector_enabled"):
            tools.append(SELECTOR)
        self.timers_section.setVisible(bool(tools))
        self.timers.show_rows([(t, *timer_text(app, t)) for t in tools])
        news = list(self.news.rows)[:6] if self.news else []
        self.news_section.setVisible(bool(news))
        self.events.show_rows([(text, time.strftime("%H:%M", time.localtime(t))) for t, text in news])
        bad = app.sender.last_error
        self.trouble.setVisible(bool(bad))
        self.trouble.setText(f"The last Discord message didn't get through. {bad}" if bad else "")

    def _checks(self) -> None:
        """Only what is left to do. What is fine already takes one quiet line."""
        rows = checks(self.app)
        if rows == self._shown:
            return
        self._shown = rows
        clear(self.list)
        for c in (c for c in rows if not c.ok):
            line = QWidget()
            box = QHBoxLayout(line)
            box.setContentsMargins(0, 9, 0, 9)
            box.setSpacing(13)
            words = QVBoxLayout()
            words.setSpacing(2)
            words.addWidget(label(c.title + (" (optional)" if c.ok is None else ""), wrap=True))
            if c.help:
                words.addWidget(label(c.help, "dim", theme.SMALL, wrap=True))
            box.addLayout(words, 1)
            if c.button:
                box.addWidget(button(c.button, lambda where=c.page: self.go(where)))
            self.list.addWidget(line)
        done = [c.title[0].lower() + c.title[1:] if not c.title.startswith(("Sol", "Discord")) else c.title for c in rows if c.ok]
        if done:
            self.list.addSpacing(6)
            self.list.addWidget(label(f"Done: {', '.join(done)}", "good", theme.SMALL, wrap=True))

    def _run(self, now: float) -> None:
        app, e = self.app, self.app.engine
        t = app.stats.totals("Last run")
        self.sums.show_rows([("Running for", ago(now - e.started_at)), ("Biomes seen", f"{int(sum(t['biome'].values())):,}"),
                             *((name, f"{int(t['count'][name]):,}") for name in ("Fish caught", "Sells", "Merchant items bought", "Reconnects")
                               if t["count"][name])])
        dog = e.watchdog
        armed = dog.armed and app.cfg.get("watchdog.enabled")
        self.meter.setVisible(armed)
        if armed:
            part = dog.left_s / max(1.0, dog.timeout_s)
            self.meter.show_part(part, theme.BAD if part < 0.25 else theme.WARN if part < 0.5 else theme.GOOD)
        self.watch.setText(f"If nothing moves, it gets itself unstuck in {dog.left_s:.0f} s" if armed else
                           "" if app.cfg.get("watchdog.enabled") else "Getting unstuck is turned off, under Troubleshooting")
        self.queue.show_rows([(t.title, ("now" if t.due <= now else f"in {ago(t.due - now)}") + (", trying again" if t.attempts else ""))
                              for t in e.queue.waiting()[:5]], "Nothing in line right now")
