"""Stand-ins for Windows, Roblox and time. No test here opens Roblox, presses a key or touches the network."""
from __future__ import annotations

import numpy as np

from foumacro.core.clock import FakeClock
from foumacro.core.config import Config
from foumacro.core.engine import Engine, Services
from foumacro.core.events import EventBus
from foumacro.input.backends import DryRunBackend
from foumacro.input.guard import InputGuard
from foumacro.input.lease import WindowLease
from foumacro.input.windows import Window
from foumacro.reconnect.manager import ReconnectManager
from foumacro.routines.base import Routine
from foumacro.vision.detector import Detector
from foumacro.vision.ocr import Ocr
from foumacro.vision.roi import Points
from foumacro.vision.templates import Matcher

LINK = "https://www.roblox.com/share?code=0123456789abcdef0123456789abcdef&type=Server"
MONITOR = (1920, 1080)


class FakeWindows:
    def __init__(self):
        self.window = Window(77, 7, "Roblox", (0, 0, *MONITOR), borderless=True)
        self.front = 77
        self.idle = 100.0
        self.focus_works = True
        self.monitor = MONITOR

    def find(self, fresh=False):
        return self.window

    def foreground(self):
        return self.front

    def focus(self, hwnd):
        if self.focus_works:
            self.front = hwnd

    def idle_s(self):
        return self.idle

    def monitor_size(self, hwnd=None):
        return self.monitor

    def monitor_scale(self):
        return 1.0


class FakeFrames:
    """A picture tests can paint on. `alive` adds noise each look, like a running game."""

    def __init__(self):
        self.image = np.full((1080, 1920, 3), 60, np.uint8)
        self.alive = False
        self._n = 0

    def _now(self):
        if self.alive:
            self._n += 1
            out = self.image.copy()
            out[500:700, 800:1200] = (self._n * 37) % 255
            return out
        return self.image

    def client(self, window):
        return self._now()

    def grab(self, box):
        left, top, right, bottom = box
        return self._now()[top:bottom, left:right]

    def fill(self, roi, colour, part=1.0):
        """Paint a region, or the top `part` of it."""
        left, top, right, bottom = roi.pixels(MONITOR)
        self.image[top:top + max(1, round((bottom - top) * part)), left:right] = colour


class FakeTail:
    def __init__(self):
        self.events, self.connection, self.why, self.in_menu, self.aura = [], "joined", "", False, ""
        self.joins = 1

    def poll(self):
        out, self.events = self.events, []
        return out

    def forget(self):
        self.connection, self.why, self.in_menu, self.aura = "", "", False, ""


class FakeSystem:
    """Roblox as processes. `on_open` is what happens when the link is opened."""

    def __init__(self, windows):
        self.windows, self.running, self.opened, self.closed = windows, True, [], 0
        self.on_open = None

    def client_running(self):
        return self.running

    def starting(self):
        return self.running

    def close_client(self):
        self.running, self.windows.window, self.closed = False, None, self.closed + 1

    def open(self, url):
        self.opened.append(url)
        if self.on_open:
            self.on_open()


class Script(Routine):
    """A routine whose body is a function given by the test."""

    switch = "biome_watch.enabled"

    def __init__(self, key="job", body=None, priority=50, urgent=False, every=1e9):
        super().__init__()
        self.key, self.title, self.priority, self.urgent, self._every = key, key.title(), priority, urgent, every
        self.body = body or (lambda ctx: None)
        self.runs = self.gave_up = 0
        self.wanted = True

    def plan(self, engine, now):
        return super().plan(engine, now) if self.wanted else None

    def every_s(self, cfg):
        return self._every

    def failed(self, engine, now):
        self.gave_up += 1
        super().failed(engine, now)

    def run(self, ctx):
        self.runs += 1
        self.body(ctx)


class FakeRecovery:
    def __init__(self):
        self.levels = []

    def run(self, ctx, level):
        self.levels.append(level)


class Rig:
    """An engine wired to fakes, driven one step at a time."""

    def __init__(self, tmp_path, *routines, real_recovery=None):
        self.cfg = Config(tmp_path / "home")
        self.cfg.set("server.link", LINK)
        self.clock, self.bus = FakeClock(), EventBus()
        self.windows, self.frames, self.tail = FakeWindows(), FakeFrames(), FakeTail()
        self.points = Points(self.cfg)
        self.samples = tmp_path / "samples"
        self.matcher = Matcher([self.samples], self.points, self.cfg)
        self.ocr = Ocr(self.cfg)
        self.ocr._installed = False
        self.detector = Detector(self.cfg, self.clock, self.windows, self.frames, self.points, self.matcher, self.ocr,
                                 tail=self.tail)
        self.backend = DryRunBackend(record=True)
        self.lease = WindowLease(self.cfg, self.windows)
        self.guard = InputGuard(self.backend, self.lease, self.clock)
        self.system = FakeSystem(self.windows)
        self.recovery = real_recovery or FakeRecovery()
        self.reconnector = ReconnectManager(self.cfg, self.bus, self.system, self.windows, self.detector, self.points)
        self.services = Services(self.windows, self.frames, self.points, self.matcher, self.ocr, self.detector,
                                 recovery=self.recovery, reconnector=self.reconnector)
        self.engine = Engine(self.cfg, self.bus, self.clock, self.guard, self.lease, self.services, routines)
        self.seen = []
        self.bus.on("*", lambda kind, data: self.seen.append((kind, data)))

    def start(self):
        assert self.engine.start(threaded=False)
        self.engine.step()                  # STARTING -> RUNNING
        return self

    def run(self, steps=1):
        for _ in range(steps):
            self.engine.step()

    def kinds(self, kind):
        return [d for k, d in self.seen if k == kind]

    def sent(self, kind="key"):
        return [s[1:] for s in self.backend.sent if s[0] == kind]

    def left_down(self):
        """Keys and buttons whose last event was a press: must always be empty after a step."""
        last = {}
        for s in self.backend.sent:
            if s[0] in ("key", "mouse"):
                last[s[1]] = s[2]
        return [k for k, v in last.items() if v == "down"]
