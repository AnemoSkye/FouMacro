"""Diagnostics: the self-scan, what went wrong before, and how FouMacro gets itself going again."""
from __future__ import annotations

import time

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QHBoxLayout, QVBoxLayout, QWidget

from ...core.health import diagnose
from ..status import state_pill
from ..widgets import Bound, Mark, Page, Pill, Section, button, clear, label

SCREENS = {"closed": "Roblox is not open", "loading": "The game is loading", "title": "The title screen is showing",
           "in_game": "You're in the game", "disconnected": "Roblox was disconnected"}
OUTCOME = {"worked": ("Fixed", "good"), "came back": ("Came back", "warn"), "": ("Not sure yet", "off")}


class Health(Page):
    def __init__(self, app, go):
        super().__init__("Health check", "When a job gets stuck, FouMacro looks at all of this first. Then it picks the smallest fix.")
        self.app, self.go = app, go
        self.pill = Pill()
        s = Section("Right now", right=self.pill)
        self.list = QVBoxLayout()
        self.list.setSpacing(4)
        s.add(self.list, 6)
        line = QHBoxLayout()
        line.addWidget(button("Check again", self.scan))
        self.found = label("", wrap=True)
        line.addWidget(self.found, 1)
        s.add(line, 10)
        self.add(s)

        self.past = Section("What went wrong before")
        self.rows = QVBoxLayout()
        self.rows.setSpacing(2)
        self.past.add(self.rows, 6)
        self.add(self.past)

        b = Bound(app.cfg)
        fix = Section("Getting unstuck")
        fix.row("Get unstuck automatically", "When nothing on screen has moved for this long", b.number("watchdog.timeout_s", 20, 120, "s"),
                b.switch("watchdog.enabled"), tip="It lets go of all keys, looks for the cause, and starts the job again after the fix.")
        fix.row("Rejoin the server after", "If smaller fixes didn't help this many times", b.number("watchdog.max_recoveries", 1, 10, "tries"))
        fix.row("Stop after", "This many fixes in half an hour means something is really wrong", b.number("watchdog.breaker_fixes", 3, 40, "fixes"),
                tip="It then stops, sends you a message and tries once more after a rest. After the third time it waits for you.")
        fix.row("Rest before trying again", "Twice as long every time", b.number("watchdog.breaker_rest_min", 1, 120, "min"))
        self.add(fix)
        self.end()
        self._shown = None
        self.scan()

    def scan(self) -> None:
        """The same look the watchdog takes, without letting go of anything."""
        look = self.app.engine.look(release=False)
        roblox = {"ok": "Roblox is open", "none": "Roblox is not open", "minimised": "Roblox is minimised", "hung": "Roblox isn't responding"}[look.window]
        rows = [(look.window == "ok", roblox)]
        if look.window != "none":
            rows += [(look.front or None, "Roblox is in front" if look.front else "Another window is in front of Roblox"),
                     (look.screen == "in_game", look.trouble or SCREENS[look.screen])]
        rows += [
                (not look.keys, f"{', '.join(look.keys)} seems to be held down" if look.keys else "No key is stuck"),
                (not look.menu, f"{look.menu} is open" if look.menu else "No game window is in the way"),
                (self.app.ocr.available, "The text reader works" if self.app.ocr.available else "The text reader is off or missing")]
        clear(self.list)
        for ok, text in rows:
            line = QHBoxLayout()
            line.setSpacing(12)
            line.addWidget(Mark("done" if ok else "todo" if ok is None else "look"))
            line.addWidget(label(text, "" if ok else "dim" if ok is None else "warn", wrap=True), 1)
            self.list.addLayout(line)
        found = diagnose(look)
        self.found.setText("Everything looks right" if found.cause == "standing still" else f"{found.words}. This would be fixed by itself during a run"
                           if look.window != "none" else "Open Sol's RNG to check the rest")

    def refresh(self) -> None:
        h = self.app.engine.health
        self.pill.show_state(*state_pill(self.app))
        rows = [(i.wall, i.outcome, i.fix) for i in list(h.incidents)[-12:]]
        if rows == self._shown:
            return
        self._shown = rows
        clear(self.rows)
        for i in reversed(list(h.incidents)[-12:]):
            w = QWidget()
            line = QHBoxLayout(w)
            line.setContentsMargins(0, 6, 0, 6)
            line.setSpacing(12)
            line.addWidget(label(time.strftime("%H:%M", time.localtime(i.wall)), "dim"), 0, Qt.AlignmentFlag.AlignTop)
            words = QVBoxLayout()
            words.setSpacing(1)
            words.addWidget(label(f"{i.title}: {i.words}", wrap=True))
            words.addWidget(label(f"While: {i.step or 'starting'}. Fix: {i.fixed}" + (f", try {i.tries}" if i.tries > 1 else ""), "dim", 9.75, wrap=True))
            line.addLayout(words, 1)
            line.addWidget(Pill(*OUTCOME[i.outcome]))
            self.rows.addWidget(w)
        if not rows:
            self.rows.addWidget(label("Nothing got stuck since FouMacro was opened.", "faint", wrap=True))
