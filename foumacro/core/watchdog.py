"""Notices when a step is stuck: the picture and the game state have both stopped changing."""
from __future__ import annotations

import threading

import numpy as np

from .clock import Clock


class Watchdog:
    """Armed while a step runs. Clicking a frozen screen is not progress, so only the picture and the detected
    game state count."""

    def __init__(self, clock: Clock, timeout_s: float = 35.0, diff: float = 0.6):
        self.clock = clock
        self.timeout_s = timeout_s
        self.diff = diff
        self._lock = threading.Lock()
        self._armed = False
        self._last = clock.now()
        self._extra = 0.0
        self._frame: np.ndarray | None = None
        self._state = None
        self.last_diff = 0.0

    def arm(self) -> None:
        with self._lock:
            self._armed, self._last, self._extra = True, self.clock.now(), 0.0

    def disarm(self) -> None:
        with self._lock:
            self._armed = False

    def allow(self, seconds: float) -> None:
        with self._lock:
            self._extra = max(0.0, seconds)
            self._last = self.clock.now()

    def feed(self, frame: np.ndarray | None, state=None) -> None:
        """A small grey picture of the game and the detected state. No picture is not progress."""
        with self._lock:
            moved = False
            if frame is not None:
                if self._frame is None or self._frame.shape != frame.shape:
                    moved = True
                else:
                    self.last_diff = float(np.abs(frame.astype(np.int16) - self._frame.astype(np.int16)).mean())
                    moved = self.last_diff >= self.diff
                if moved:
                    self._frame = frame.copy()
            if state != self._state:
                self._state, moved = state, True
            if moved:
                self._last, self._extra = self.clock.now(), 0.0

    @property
    def quiet_s(self) -> float:
        return self.clock.now() - self._last

    @property
    def left_s(self) -> float:
        """Seconds until a stall is called."""
        with self._lock:
            return max(0.0, self.timeout_s + self._extra - (self.clock.now() - self._last))

    @property
    def armed(self) -> bool:
        return self._armed

    def stalled(self) -> bool:
        return self._armed and self.left_s <= 0
