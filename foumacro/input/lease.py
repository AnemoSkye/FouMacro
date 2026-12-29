"""The window lease: input goes out only while Roblox is the window in front.

A normal, unfocused Roblox window ignores ordinary keystrokes, so there is no honest way to play in the background on
the same desktop. The lease makes that rule explicit. In `isolated` mode (a VM or a second Windows session that only
FouMacro uses) it takes the front without waiting for you to be idle, because nobody else is there.
"""
from __future__ import annotations

from ..core.errors import FocusLost


class WindowLease:
    def __init__(self, cfg, windows):
        self.cfg, self.windows = cfg, windows
        self.window = None
        self.soft = False               # the last refusal was only "you are using the PC"
        self.previous = 0               # the window that was in front before we took it

    @property
    def eager(self) -> bool:
        return self.cfg.get("input.session") == "isolated" or self.cfg.get("input.focus") == "always"

    def acquire(self, ctx) -> None:
        """Roblox in front, or FocusLost."""
        self.soft = False
        w = self.windows.find(fresh=True)
        if w is None:
            raise FocusLost("Roblox has no window right now")
        self.window = w
        self.previous = 0
        front = self.windows.foreground()
        if front == w.hwnd:
            return
        if not self.eager and self.windows.idle_s() < float(self.cfg.get("input.idle_s")):
            self.soft = True
            raise FocusLost("Waiting for you to pause: Roblox needs the front for this")
        self.previous = front
        for _ in range(4):
            self.windows.focus(w.hwnd)
            ctx.sleep(0.25)
            if self.windows.foreground() == w.hwnd:
                ctx.sleep(0.15)
                return
        raise FocusLost("Windows would not bring Roblox to the front")

    def require(self) -> None:
        """Before every press. Cheap: one foreground check."""
        if self.window is None or self.windows.foreground() != self.window.hwnd:
            raise FocusLost("Roblox went to the back, input stopped")


class OpenLease:
    """For dry runs: there is nothing to protect, since no input is sent."""

    window = None
    soft = False
    previous = 0

    def acquire(self, ctx) -> None:
        return None

    def require(self) -> None:
        return None
