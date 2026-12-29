"""The only door to the keyboard and mouse.

Every press is written into a release table before it is sent, checked against the running step's token, and refused
unless Roblox is in front. Leaving a transaction, for any reason at all, lets go of everything in the table.
"""
from __future__ import annotations

import logging
import threading
from contextlib import contextmanager

from ..core.clock import Clock
from ..core.errors import Cancelled
from ..core.token import CancelToken

log = logging.getLogger("foumacro.input")


class InputGuard:
    def __init__(self, backend, lease, clock: Clock):
        self.backend, self.lease, self.clock = backend, lease, clock
        self._lock = threading.RLock()
        self._held: dict[tuple[str, str], int] = {}     # (kind, name) -> token id
        self._current: CancelToken | None = None
        self._locked = False
        self.last_input = 0.0

    # ---------------------------------------------------------------- transactions
    @contextmanager
    def transaction(self, token: CancelToken):
        """The step owning `token` may press things inside this block, and nothing stays held after it."""
        with self._lock:
            self._current = token
        try:
            yield self
        finally:
            with self._lock:
                if self._current is token:
                    self._current = None
                    self._release_locked()
                else:                       # a newer step took over: let go only of our own
                    self._release_locked(token.id)

    def _may_press(self, token: CancelToken) -> None:
        if self._locked:
            raise Cancelled("kill")
        token.check()
        if token is not self._current:
            raise Cancelled("stale")        # a step that was replaced woke up late
        self.lease.require()

    # ---------------------------------------------------------------- held keys and buttons
    def down(self, token: CancelToken, key: str) -> None:
        self._press(token, "key", key)

    def up(self, key: str) -> None:
        self._lift("key", key)

    def button_down(self, token: CancelToken, name: str = "left") -> None:
        self._press(token, "mouse", name)

    def button_up(self, name: str = "left") -> None:
        self._lift("mouse", name)

    def _press(self, token: CancelToken, kind: str, name: str) -> None:
        with self._lock:                    # check and press as one: a kill can't slip in between
            self._may_press(token)
            self._held[(kind, name)] = token.id
            self.last_input = self.clock.now()
            self._send(kind, name, True)

    def _lift(self, kind: str, name: str) -> None:
        """Always allowed: letting go is never refused."""
        with self._lock:
            self._send(kind, name, False)
            self._held.pop((kind, name), None)

    def _send(self, kind: str, name: str, down: bool) -> None:
        (self.backend.key if kind == "key" else self.backend.button)(name, down)

    @contextmanager
    def holding(self, token: CancelToken, *keys: str):
        """Keys held for the length of the block."""
        try:
            for k in keys:
                self.down(token, k)
            yield
        finally:
            for k in reversed(keys):
                self.up(k)

    @contextmanager
    def dragging(self, token: CancelToken, button: str = "right"):
        try:
            self.button_down(token, button)
            yield
        finally:
            self.button_up(button)

    # ---------------------------------------------------------------- one-shot input
    def move(self, token: CancelToken, x: int, y: int) -> None:
        with self._lock:
            self._may_press(token)
            self.last_input = self.clock.now()
            self.backend.move(x, y)

    def nudge(self, token: CancelToken, dx: int, dy: int) -> None:
        with self._lock:
            self._may_press(token)
            self.backend.nudge(dx, dy)

    def scroll(self, token: CancelToken, notches: int) -> None:
        with self._lock:
            self._may_press(token)
            self.backend.scroll(notches)

    def type_char(self, token: CancelToken, ch: str) -> None:
        with self._lock:
            self._may_press(token)
            self.last_input = self.clock.now()
            self.backend.char(ch)

    def chord(self, keys: list[str]) -> bool:
        """A global shortcut, such as your clip recorder's. Sent whole under the lock, and never while keys are held."""
        with self._lock:
            if self._locked or self._held:
                return False
            sent = []
            try:
                for k in keys:
                    sent.append(k)
                    self.backend.key(k, True)
            finally:
                for k in reversed(sent):
                    self.backend.key(k, False)
            return True

    # ---------------------------------------------------------------- letting go
    @property
    def held(self) -> list[str]:
        with self._lock:
            return [name for _, name in self._held]

    @property
    def locked(self) -> bool:
        return self._locked

    def release_all(self) -> None:
        with self._lock:
            self._release_locked()

    def free_stuck(self, release: bool = True) -> list[str]:
        """Keys Windows says are down although nothing here holds them. They are named, and let go."""
        with self._lock:
            if self._held:
                return []
            try:
                stuck = self.backend.held()
            except Exception:
                return []
            for name in stuck if release else ():
                mouse = name.endswith(" mouse")
                self._send("mouse" if mouse else "key", name.split()[0] if mouse else name, False)
            return stuck

    def _release_locked(self, only: int | None = None) -> None:
        for (kind, name), owner in list(self._held.items()):
            if only is not None and owner != only:
                continue
            for attempt in range(3):
                try:
                    self._send(kind, name, False)
                    break
                except Exception:
                    if attempt == 2:
                        log.exception("Could not release %s", name)
            self._held.pop((kind, name), None)

    def kill(self) -> None:
        """Lock the door, let go of everything held, then lift every key the macro can press just in case."""
        with self._lock:
            self._locked = True
            self._release_locked()
            try:
                self.backend.sweep()
            except Exception:
                log.exception("Key sweep failed")

    def unlock(self) -> None:
        with self._lock:
            self._locked = False
