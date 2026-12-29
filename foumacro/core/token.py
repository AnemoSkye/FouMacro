"""One token per running step. Cancelling it fences the step off: the input guard refuses anything it still tries."""
from __future__ import annotations

import itertools
import threading

from .errors import Cancelled

_ids = itertools.count(1)


class CancelToken:
    def __init__(self, label: str = ""):
        self.id = next(_ids)
        self.label = label
        self._reason: str | None = None
        self._lock = threading.Lock()
        self.event = threading.Event()          # set on cancel: whoever sleeps on it wakes at once

    def cancel(self, reason: str) -> bool:
        """The first reason wins, except that stop and kill override a softer one."""
        with self._lock:
            if self._reason is not None and not (reason in ("stop", "kill") and self._reason not in ("stop", "kill")):
                return False
            self._reason = reason
            self.event.set()
            return True

    @property
    def reason(self) -> str | None:
        return self._reason

    @property
    def cancelled(self) -> bool:
        return self._reason is not None

    def check(self) -> None:
        if self._reason is not None:
            raise Cancelled(self._reason)
