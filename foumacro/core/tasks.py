"""Tasks, the queue that orders them, and the context a running task works through."""
from __future__ import annotations

import heapq
import itertools
import threading
from collections.abc import Callable
from dataclasses import dataclass, field

from .clock import Clock
from .errors import Cancelled
from .token import CancelToken


@dataclass
class Task:
    """`key` names the task, not the instance: the queue holds at most one task per key."""

    key: str
    title: str
    run: Callable[["TaskContext"], None]
    priority: int = 50                  # lower runs first
    due: float = 0.0
    attempts: int = 0
    max_attempts: int = 3
    urgent: bool = False                # asks a running task to give way
    needs_input: bool = True
    data: dict = field(default_factory=dict)


class TaskQueue:
    """A priority queue that can't hold duplicates: adding a key again only moves the waiting task forward."""

    def __init__(self):
        self._lock = threading.RLock()
        self._waiting: dict[str, Task] = {}
        self._active: Task | None = None
        self._seq = itertools.count()
        self._order: dict[str, int] = {}

    def push(self, task: Task) -> bool:
        """True if it was added. A key that is running now is refused, one that is waiting is merged."""
        with self._lock:
            if self._active is not None and self._active.key == task.key:
                return False
            old = self._waiting.get(task.key)
            if old is not None:
                old.due = min(old.due, task.due)
                old.priority = min(old.priority, task.priority)
                old.urgent = old.urgent or task.urgent
                return False
            self._waiting[task.key] = task
            self._order[task.key] = next(self._seq)
            return True

    def pop_due(self, now: float) -> Task | None:
        with self._lock:
            ready = [(t.priority, t.due, self._order[k], k) for k, t in self._waiting.items() if t.due <= now]
            if not ready or self._active is not None:
                return None
            key = heapq.nsmallest(1, ready)[0][3]
            self._active = self._waiting.pop(key)
            self._order.pop(key, None)
            return self._active

    def finish(self, task: Task) -> None:
        with self._lock:
            if self._active is task:
                self._active = None

    def requeue(self, task: Task, due: float) -> None:
        """Put a task that was running back in line, as the only one with its key."""
        with self._lock:
            self.finish(task)
            task.due = due
            self._waiting[task.key] = task
            self._order[task.key] = next(self._seq)

    def remove(self, key: str) -> None:
        with self._lock:
            self._waiting.pop(key, None)
            self._order.pop(key, None)

    def clear(self) -> None:
        with self._lock:
            self._waiting.clear()
            self._order.clear()

    def has(self, key: str) -> bool:
        with self._lock:
            return key in self._waiting or (self._active is not None and self._active.key == key)

    def better_waiting(self, than: Task, now: float, urgent: bool = False) -> bool:
        """Is something due that should run before `than` carries on? `urgent`: something that can't wait a minute."""
        with self._lock:
            return any(t.due <= now and t.priority < than.priority and (t.urgent or not urgent) for t in self._waiting.values())

    @property
    def active(self) -> Task | None:
        return self._active

    def waiting(self) -> list[Task]:
        with self._lock:
            return sorted(self._waiting.values(), key=lambda t: (t.due, t.priority))

    def __len__(self) -> int:
        with self._lock:
            return len(self._waiting)


class TaskContext:
    """What a running task may use. Every wait goes through here, so a cancelled task stops at once."""

    TICK = 0.02

    def __init__(self, engine, task: Task, token: CancelToken, clock: Clock, deadline_s: float | None = None):
        self.engine = engine
        self.task = task
        self.token = token
        self.clock = clock
        self.deadline = clock.now() + deadline_s if deadline_s else None
        self.step_name = ""

    # shortcuts, so routines read plainly
    @property
    def cfg(self):
        return self.engine.cfg

    @property
    def world(self):
        return self.engine.world

    @property
    def guard(self):
        return self.engine.guard

    @property
    def services(self):
        return self.engine.services

    def check(self) -> None:
        self.token.check()
        if self.deadline is not None and self.clock.now() > self.deadline:
            raise Cancelled("deadline")

    def step(self, name: str) -> None:
        """Say what is being done now (shown at the top of the window)."""
        self.check()
        self.step_name = name
        self.engine.on_step(self.task, name)

    def sleep(self, seconds: float) -> None:
        end = self.clock.now() + seconds
        while True:
            self.check()
            left = end - self.clock.now()
            if left <= 0:
                return
            if left > self.TICK:                    # asleep until it is over or the step is cancelled
                self.clock.wait(min(left - self.TICK / 2, self._until_deadline()), self.token.event)
            else:                                   # the last bit by the exact timer: walks need it
                self.clock.sleep(left)

    def _until_deadline(self) -> float:
        return 1e9 if self.deadline is None else max(0.001, self.deadline - self.clock.now() + 0.001)

    def pause(self, seconds: float) -> None:
        """Sleep scaled by the PC speed setting: for waits on the game's own drawing."""
        self.sleep(seconds * self.pace)

    @property
    def pace(self) -> float:
        return min(3.0, max(0.5, float(self.cfg.get("input.pace"))))

    def wait_for(self, look: Callable, seconds: float, every: float = 0.15):
        """The first truthy look() within `seconds` (scaled by PC speed), else None."""
        end = self.clock.now() + seconds * max(1.0, self.pace)
        while True:
            self.check()
            got = look()
            if got:
                return got
            if self.clock.now() >= end:
                return None
            self.sleep(every)

    def expect_still(self, seconds: float) -> None:
        """The screen may honestly not change for this long: the watchdog waits that much more."""
        self.engine.watchdog.allow(seconds)

    def should_yield(self, urgent: bool = False) -> bool:
        return self.engine.queue.better_waiting(self.task, self.clock.now(), urgent)
