"""The engine's state machine. Every change goes through `to`, so an impossible jump is an error and not a mystery."""
from __future__ import annotations

import threading
from enum import Enum


class State(str, Enum):
    IDLE = "idle"
    STARTING = "starting"
    RUNNING = "running"
    PAUSED = "paused"
    RECOVERING = "recovering"
    RECONNECTING = "reconnecting"
    STOPPING = "stopping"
    KILLED = "killed"


S = State
TRANSITIONS: dict[State, set[State]] = {
    S.IDLE: {S.STARTING, S.KILLED},
    S.STARTING: {S.RUNNING, S.RECONNECTING, S.PAUSED, S.STOPPING, S.KILLED},
    S.RUNNING: {S.PAUSED, S.RECOVERING, S.RECONNECTING, S.STOPPING, S.KILLED},
    S.PAUSED: {S.RUNNING, S.RECONNECTING, S.STOPPING, S.KILLED},
    S.RECOVERING: {S.RUNNING, S.PAUSED, S.RECONNECTING, S.STOPPING, S.KILLED},
    S.RECONNECTING: {S.RUNNING, S.PAUSED, S.STOPPING, S.KILLED},
    S.STOPPING: {S.IDLE, S.KILLED},
    S.KILLED: {S.IDLE, S.STARTING},
}
ACTIVE = {S.STARTING, S.RUNNING, S.PAUSED, S.RECOVERING, S.RECONNECTING}


class InvalidTransition(RuntimeError):
    pass


class StateMachine:
    def __init__(self, on_change=None):
        self._state = State.IDLE
        self._why = ""
        self._lock = threading.RLock()
        self._on_change = on_change

    @property
    def state(self) -> State:
        return self._state

    @property
    def why(self) -> str:
        return self._why

    @property
    def active(self) -> bool:
        return self._state in ACTIVE

    def can(self, new: State) -> bool:
        return new in TRANSITIONS[self._state]

    def to(self, new: State, why: str = "") -> None:
        with self._lock:
            old = self._state
            if new is old:
                self._why = why or self._why
                return
            if new not in TRANSITIONS[old]:
                raise InvalidTransition(f"{old.value} -> {new.value}")
            self._state, self._why = new, why
        if self._on_change:
            self._on_change(old, new, why)
