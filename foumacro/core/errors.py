"""The ways a step can end early. The engine decides what each one means; routines just let them through."""
from __future__ import annotations


class MacroError(Exception):
    """Base class."""


class Cancelled(MacroError):
    """The step was called off from outside: stop, pause, kill, stall, disconnect, preempt or deadline."""

    def __init__(self, reason: str = "stop"):
        super().__init__(reason)
        self.reason = reason


class FocusLost(MacroError):
    """Roblox is not the window in front, so no input was sent."""


class StepFailed(MacroError):
    """The game did not do what the step expected. Safe to try again later."""


class NotReady(MacroError):
    """Something the step needs is missing (a calibration, the OCR package, a setting). Retrying won't help."""


class NeedsRejoin(MacroError):
    """The game itself is stuck (a window that no longer closes). Only joining again clears it."""
