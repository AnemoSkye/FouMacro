"""What each part of FouMacro costs: how often it runs, how long it takes and how much processor time it burns."""
from __future__ import annotations

import collections
import threading
import time
from contextlib import contextmanager
from dataclasses import dataclass

WINDOW_S = 60.0


@dataclass(frozen=True)
class Cost:
    name: str
    calls: int                  # in the last minute
    ms: float                   # average length of one
    worst_ms: float
    cpu: float                  # per cent of one processor core


class Profiler:
    """`with profiler.span("screen"):` around the work. Costs about two microseconds itself."""

    def __init__(self, now=time.perf_counter, cpu=time.thread_time):
        self._now, self._cpu = now, cpu
        self._lock = threading.Lock()
        self._rows: dict[str, collections.deque] = {}

    @contextmanager
    def span(self, name: str):
        t, c = self._now(), self._cpu()
        try:
            yield
        finally:
            self.add(name, self._now() - t, self._cpu() - c)

    def add(self, name: str, seconds: float, cpu_s: float = 0.0) -> None:
        with self._lock:
            self._rows.setdefault(name, collections.deque(maxlen=2000)).append((self._now(), seconds, cpu_s))

    def costs(self) -> list[Cost]:
        """The last minute, the most expensive part first."""
        out, now = [], self._now()
        with self._lock:
            for name, rows in self._rows.items():
                while rows and now - rows[0][0] > WINDOW_S:
                    rows.popleft()
                if rows:
                    took = [r[1] for r in rows]
                    out.append(Cost(name, len(rows), 1000 * sum(took) / len(rows), 1000 * max(took),
                                    100 * sum(r[2] for r in rows) / WINDOW_S))
        return sorted(out, key=lambda c: -c.cpu)


PROFILER = Profiler()           # one for the whole program: the parts it measures sit on different threads
span = PROFILER.span
