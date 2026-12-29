"""Time behind an interface, so tests can run hours of macro time in milliseconds."""
from __future__ import annotations

import sys
import time


def fine_timer() -> None:
    """Windows wakes a sleeping program every 16 ms unless asked for 1 ms. A walk needs its keys up on time."""
    if sys.platform == "win32":
        import ctypes
        ctypes.WinDLL("winmm").timeBeginPeriod(1)


class Clock:
    """Real time."""

    def now(self) -> float:
        """Seconds that only ever go forward. Use for waits and due times."""
        return time.perf_counter()                  # monotonic() moves in steps of 16 ms on Windows before Python 3.13

    def wall(self) -> float:
        """Epoch seconds. Use for timestamps people read, and for due times that survive a restart."""
        return time.time()

    def sleep(self, seconds: float) -> None:
        if seconds > 0:
            time.sleep(seconds)

    def wait(self, seconds: float, event) -> bool:
        """Sleep that ends the moment `event` (a threading.Event) is set. The thread costs nothing meanwhile."""
        return event.wait(max(0.0, seconds))


class FakeClock(Clock):
    """Time that moves only when something sleeps. `on_sleep` lets a test act in the middle of a wait."""

    def __init__(self, start: float = 1000.0):
        self.t = start
        self.on_sleep = None

    def now(self) -> float:
        return self.t

    def wall(self) -> float:
        return 1_700_000_000.0 + self.t

    def sleep(self, seconds: float) -> None:
        self.t += max(0.0, seconds)
        if self.on_sleep:
            self.on_sleep(self.t)

    def wait(self, seconds: float, event) -> bool:
        if not event.is_set():
            self.sleep(min(seconds, 0.02))          # in small steps, so `on_sleep` can act in between
        return event.is_set()

    def advance(self, seconds: float) -> None:
        self.t += seconds
