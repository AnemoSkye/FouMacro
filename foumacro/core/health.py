"""Finds out why the macro got stuck, and picks the smallest thing that can fix it.

    look       window, focus, keys that are still down, loading or disconnect screen, an open menu, the last thing done
    diagnose   one cause, in words
    choose     the next step on that cause's ladder, with a longer wait each time, or a break when nothing helps

It decides and keeps the record. The engine carries the fix out.
"""
from __future__ import annotations

import collections
import logging
import threading
from dataclasses import dataclass

log = logging.getLogger("foumacro.health")

WINDOW_S = 1800.0               # the breaker counts fixes over the last half hour
CALM_S = 600.0                  # this long without trouble and the ladder starts at the bottom again
WAITS = (0.0, 4.0, 10.0, 25.0, 60.0)

FIXES = {
    "focus": "brought Roblox to the front", "popups": "closed what was open", "reset": "reset the character",
    "settings": "loaded the settings again and reset the character", "start": "pressed Start on the title screen",
    "wait": "gave the game time", "rejoin": "rejoined the server", "pause": "paused the run",
}
LADDERS = {                     # from the gentlest fix up
    "closed": ("rejoin",),
    "disconnected": ("rejoin",),
    "not responding": ("wait", "rejoin"),
    "title": ("start",),
    "loading": ("wait", "rejoin"),
    "background": ("focus", "popups", "rejoin"),
    "stuck keys": ("popups", "reset", "settings", "rejoin"),
    "menu open": ("popups", "reset", "settings", "rejoin"),
    "standing still": ("popups", "reset", "settings", "rejoin"),
}


@dataclass(frozen=True)
class Look:
    """The facts, as they were when the failsafe went off."""

    window: str = "ok"          # ok, none, minimised or hung
    front: bool = True
    keys: tuple = ()            # still down after everything was let go
    screen: str = "in_game"
    trouble: str = ""
    menu: str = ""              # which window of the game is open
    task: str = ""
    step: str = ""
    quiet_s: float = 0.0        # without anything changing on screen
    input_s: float = 0.0        # since FouMacro last pressed something


@dataclass(frozen=True)
class Diagnosis:
    cause: str
    words: str


def diagnose(look: Look) -> Diagnosis:
    """The first cause that explains it, worst first."""
    if look.window == "none":
        return Diagnosis("closed", "Roblox has no window any more")
    if look.trouble:
        return Diagnosis("disconnected", look.trouble)
    if look.window == "hung":
        return Diagnosis("not responding", "Windows says Roblox is not responding")
    if look.screen == "title":
        return Diagnosis("title", "The game went back to its title screen")
    if look.window == "minimised" or not look.front:
        return Diagnosis("background", "Roblox was minimised" if look.window == "minimised" else "Another window was in front of Roblox")
    if look.screen in ("loading", "disconnected"):
        return Diagnosis("loading", "The game is still loading")
    if look.keys:
        return Diagnosis("stuck keys", f"{', '.join(look.keys)} stayed pressed")
    if look.menu:
        return Diagnosis("menu open", f"{look.menu} was still open")
    return Diagnosis("standing still", f"Nothing on screen changed for {look.quiet_s:.0f} s")


@dataclass
class Incident:
    wall: float
    task: str                   # key of the job that was stuck
    title: str
    step: str
    cause: str
    words: str
    fix: str
    tries: int                  # in a row
    outcome: str = ""           # worked, came back, or nothing yet
    keys: tuple = ()

    @property
    def fixed(self) -> str:
        return FIXES.get(self.fix, self.fix)


class Health:
    def __init__(self, clock, cfg, bus=None):
        self.clock, self.cfg, self.bus = clock, cfg, bus
        self.incidents: collections.deque[Incident] = collections.deque(maxlen=200)
        self._lock = threading.RLock()
        self._row: dict[str, int] = {}          # fixes in a row for each job
        self._last = -1e9
        self._times: collections.deque[float] = collections.deque()
        self.trips = 0                          # breaks in a row
        self.open_until = 0.0

    # ---------------------------------------------------------------- choosing
    def choose(self, look: Look, task: str, title: str) -> tuple[Incident, float]:
        """What to do now, and how long to wait before it. The fix 'pause' means the breaker has tripped."""
        with self._lock:
            now = self.clock.now()
            if now - self._last > CALM_S:
                self._row.clear()
            self._last = now
            self._mark(task, "came back")
            found = diagnose(look)
            n = self._row[task] = self._row.get(task, 0) + 1
            while self._times and now - self._times[0] > WINDOW_S:
                self._times.popleft()
            self._times.append(now)
            ladder = LADDERS[found.cause]
            most = int(self.cfg.get("watchdog.max_recoveries"))
            if len(self._times) > int(self.cfg.get("watchdog.breaker_fixes")):
                fix = "pause"
                self._trip(now)
            elif n > most:
                fix = "rejoin"
                self._row[task] = 0
            else:
                fix = ladder[min(n, len(ladder)) - 1]
            it = Incident(self.clock.wall(), task, title, look.step, found.cause, found.words, fix, n, keys=look.keys)
            self.incidents.append(it)
        log.warning("%s got stuck at '%s'. Cause: %s. Fix: %s (try %d)", title, look.step or "start", found.words, it.fixed, n)
        if self.bus is not None:
            self.bus.emit("incident", item=it)
        return it, 0.0 if fix in ("pause", "rejoin", "start") else WAITS[min(n, len(WAITS)) - 1]

    def _trip(self, now: float) -> None:
        self.trips += 1
        self._times.clear()
        self.open_until = now + 60.0 * float(self.cfg.get("watchdog.breaker_rest_min")) * 2 ** (self.trips - 1)

    # ---------------------------------------------------------------- how it went
    def worked(self, task: str) -> None:
        """That task finished properly."""
        with self._lock:
            if self._row.pop(task, 0) or any(i.task == task and not i.outcome for i in self.incidents):
                self._mark(task, "worked")
            if self.trips and self.clock.now() - self._last > CALM_S:
                self.trips = 0

    def _mark(self, task: str, outcome: str) -> None:
        for it in reversed(self.incidents):
            if it.task == task and not it.outcome:
                it.outcome = outcome

    def may_try_again(self) -> bool:
        """After a break: is it time for one more go? Not after the third break in a row, then it needs a person."""
        return 0 < self.trips < 3 and self.clock.now() >= self.open_until > 0

    def fresh(self) -> None:
        """A new run, or you pressed Continue: the breaker is closed again."""
        with self._lock:
            self._row.clear()
            self._times.clear()
            self.trips, self.open_until = 0, 0.0

    @property
    def fixes_lately(self) -> int:
        now = self.clock.now()
        return sum(now - t <= WINDOW_S for t in self._times)
