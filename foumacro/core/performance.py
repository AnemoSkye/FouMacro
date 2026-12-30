"""How hard FouMacro may work, and how much of the PC it is using. The game comes first: anything that can wait, waits."""
from __future__ import annotations

import gc
import os
import sys
import threading
import time
from dataclasses import dataclass


@dataclass(frozen=True)
class Mode:
    """light is what the window calls Eco mode."""

    key: str
    scan_s: float           # between two looks at the screen while running
    chat_s: float           # between two looks at the chat
    threads: int            # processor threads for reading text
    idle_free_s: float      # the text reader is let go after this long without work
    ui_s: float             # between two updates of the window


MODES = {m.key: m for m in (Mode("light", 2.0, 10.0, 1, 60, 1.2), Mode("balanced", 1.0, 5.0, 2, 180, 0.5),
                          Mode("quick", 0.5, 4.0, 2, 600, 0.4))}
PASSIVE_S = 2.0             # between two looks while nothing runs


def mode(cfg) -> Mode:
    return MODES.get(cfg.get("performance.mode"), MODES["balanced"])


def eco(cfg) -> bool:
    return mode(cfg).key == "light"


def step_back() -> None:
    """Called by a thread that can wait: the game and Windows get the processor first."""
    if sys.platform == "win32":
        import ctypes
        k = ctypes.WinDLL("kernel32")
        k.GetCurrentThread.restype = ctypes.c_void_p
        k.SetThreadPriority(ctypes.c_void_p(k.GetCurrentThread()), -1)


def give_back() -> None:
    """Hand memory that nothing uses back to Windows, so the game can have it. For quiet moments only: it takes a few milliseconds."""
    gc.collect()
    if sys.platform == "win32":
        import ctypes
        k = ctypes.WinDLL("kernel32")
        k.GetCurrentProcess.restype = ctypes.c_void_p
        k.K32EmptyWorkingSet(ctypes.c_void_p(k.GetCurrentProcess()))


SMALL_GB, SMALL_CORES = 8.5, 4


def small_pc() -> str:
    """Why this PC is better off in Eco mode, or '' if it has room to spare."""
    import psutil
    gb, cores = psutil.virtual_memory().total / 2**30, psutil.cpu_count(logical=False) or os.cpu_count() or 1
    if gb <= SMALL_GB:
        return f"This PC has {round(gb)} GB of memory"
    return f"This PC has {cores} processor cores" if cores <= SMALL_CORES else ""


class Usage:
    """FouMacro's own share of the PC, the way Task Manager counts it. Measured at most every two seconds."""

    EVERY_S = 2.0

    def __init__(self):
        import psutil
        self._me = psutil.Process()
        self._cores = os.cpu_count() or 1
        self._lock = threading.Lock()
        self._at, self._used = time.monotonic(), self._cpu_s()
        self.cpu = 0.0                  # per cent of the whole processor
        self.memory_mb = self._memory()

    def _cpu_s(self) -> float:
        t = self._me.cpu_times()
        return t.user + t.system

    def _memory(self) -> float:
        return self._me.memory_info().rss / 1e6

    def look(self) -> "Usage":
        with self._lock:
            now = time.monotonic()
            gap = now - self._at
            if gap >= self.EVERY_S:
                used = self._cpu_s()
                self.cpu = 100 * (used - self._used) / gap / self._cores
                self._at, self._used, self.memory_mb = now, used, self._memory()
        return self

    @property
    def text(self) -> str:
        return f"CPU {self.cpu:.1f}%   {self.memory_mb:.0f} MB"
