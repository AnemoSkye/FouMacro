"""Keeps Windows from sleeping and the screen from turning off while a run is going. Without a picture nothing can be seen
or clicked. Your own power settings are back the moment the run ends."""
from __future__ import annotations

import sys

from .state import State


def ask_windows(on: bool) -> None:
    if sys.platform == "win32":
        import ctypes
        # continuous, and with it: the system and the display are needed
        ctypes.windll.kernel32.SetThreadExecutionState(0x80000003 if on else 0x80000000)


class Awake:
    """Follows the monitor's looks, because Windows ties the wish to the thread that made it."""

    def __init__(self, cfg, bus, engine, ask=ask_windows):
        self.cfg, self.engine, self._ask, self.on = cfg, engine, ask, False
        bus.on("scan", self._look)

    def _look(self, *_) -> None:
        want = self.engine.machine.active and self.engine.state is not State.PAUSED and bool(self.cfg.get("input.keep_awake"))
        if want != self.on:
            self.on = want
            self._ask(want)
