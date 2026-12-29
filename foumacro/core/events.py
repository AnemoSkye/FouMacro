"""A small thread-safe event bus. The core talks to the UI, stats and alerts only through this."""
from __future__ import annotations

import logging
import threading
from collections import defaultdict
from collections.abc import Callable

log = logging.getLogger("foumacro.events")


class EventBus:
    def __init__(self):
        self._subs: dict[str, list[Callable]] = defaultdict(list)
        self._lock = threading.Lock()

    def on(self, kind: str, fn: Callable[[str, dict], None]) -> Callable[[], None]:
        """Call fn(kind, data) for each event of `kind` ('*' for all). Returns a function that unsubscribes."""
        with self._lock:
            self._subs[kind].append(fn)

        def off():
            with self._lock:
                if fn in self._subs[kind]:
                    self._subs[kind].remove(fn)
        return off

    def emit(self, kind: str, **data) -> None:
        with self._lock:
            subs = list(self._subs[kind]) + list(self._subs["*"])
        for fn in subs:
            try:
                fn(kind, data)
            except Exception:       # one broken listener must never stop the macro
                log.exception("listener failed for %s", kind)
