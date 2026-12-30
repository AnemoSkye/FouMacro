"""Getting back into your private server, step by step, each step with its own time limit."""
from __future__ import annotations

import logging

from ..core.errors import FocusLost, StepFailed
from ..input.cursor import glide
from .links import BadLink, parse

log = logging.getLogger("foumacro.reconnect")

STEPS = ("release", "grace", "close", "launch", "window", "front", "fullscreen", "load", "start", "hud")
STEP_TEXT = {"release": "Letting go of all keys", "grace": "Giving Roblox a moment to come back by itself",
             "close": "Closing the old Roblox", "launch": "Opening the server link",
             "window": "Waiting for the Roblox window", "front": "Bringing Roblox to the front",
             "fullscreen": "Checking fullscreen at 1920x1080", "load": "Waiting for the game to load",
             "start": "Pressing Start", "hud": "Checking the game is running"}
TITLE = "On the title screen"
START_PRESSES = 4
HUD_WAIT_S = 45.0
NO_PROCESS_S = 60.0


class ReconnectManager:
    def __init__(self, cfg, bus, system, windows, detector, points):
        self.cfg, self.bus, self.system = cfg, bus, system
        self.windows, self.detector, self.points = windows, detector, points
        self.app_opens = False          # a link handed straight to the Roblox app has worked on this PC

    def problem(self) -> str:
        """Why a rejoin can't work, or ''."""
        link = self.cfg.get("server.link")
        if not link:
            return "No private server link is set"
        try:
            parse(link)
        except BadLink as e:
            return str(e)
        return ""

    def run(self, ctx, why: str) -> None:
        """Back in the game, or StepFailed after the last attempt. Cancelled passes straight through."""
        attempts = max(1, int(self.cfg.get("server.max_attempts")))
        for n in range(1, attempts + 1):
            try:
                self._attempt(ctx, n, why)
                self._say(ctx, "done", n)
                return
            except (StepFailed, FocusLost, OSError) as e:
                ctx.guard.release_all()
                log.warning("Rejoin attempt %d of %d failed: %s", n, attempts, e)
                self.bus.emit("reconnect", step="failed", attempt=n, text=str(e))
                if n == attempts:
                    raise StepFailed(str(e)) from e
                ctx.sleep(min(120, 10 * 2 ** (n - 1)))

    def _say(self, ctx, step: str, attempt: int) -> None:
        text = STEP_TEXT.get(step, "Back in the game")
        self.bus.emit("reconnect", step=step, attempt=attempt, text=text)
        if step in STEP_TEXT:
            ctx.step(text)
            log.info("Rejoin %d: %s", attempt, text)

    def _attempt(self, ctx, n: int, why: str) -> None:
        self._say(ctx, "release", n)
        ctx.guard.release_all()

        grace = float(self.cfg.get("server.grace_s"))
        if n == 1 and why == TITLE:             # nothing is wrong, the game only has to be started
            self._enter(ctx, n)
            return
        if n == 1 and grace > 0 and why.startswith("Disconnected") and self.windows.find(fresh=True) is not None:
            self._say(ctx, "grace", n)          # Roblox sometimes rejoins by itself
            if ctx.wait_for(lambda: self._look().screen in ("in_game", "title"), grace, 1.0):
                self._enter(ctx, n)
                return

        self._change_server(ctx, n, parse(self.cfg.get("server.link")))

    def _change_server(self, ctx, n: int, link) -> None:
        """Close the game, open `link`, and wait until we stand in it."""
        self._say(ctx, "close", n)
        if self.system.client_running():
            self.system.close_client()
            if not ctx.wait_for(lambda: not self.system.client_running(), 15, 0.5):
                raise StepFailed("The old Roblox would not close")
            ctx.sleep(2.0)
        self.detector.tail.forget()
        ctx.world.left_server()

        self._say(ctx, "launch", n)
        # A browser that asks first ("Open Roblox?") waits for someone to answer. So the app itself gets every second try,
        # and every try once that has worked
        direct = self.cfg.get("server.method") == "direct" or self.app_opens or n % 2 == 0
        self.system.open(link.app if direct else link.web)

        self._say(ctx, "window", n)
        began = ctx.clock.now()
        wait = float(self.cfg.get("server.launch_timeout_s"))
        while self.windows.find(fresh=True) is None:
            waited = ctx.clock.now() - began
            if waited > NO_PROCESS_S and not self.system.starting():
                raise StepFailed("Roblox did not start. In the browser, tick 'Always allow' on the Open Roblox question, "
                                 "or switch to 'Open in the Roblox app'")
            if waited > wait:
                raise StepFailed(f"No Roblox window after {wait:.0f} s")
            ctx.sleep(1.0)
        self.app_opens = self.app_opens or direct
        self._enter(ctx, n)

    def _enter(self, ctx, n: int) -> None:
        """From an open Roblox window to standing in the game."""
        self._say(ctx, "front", n)
        self._front(ctx)
        self._say(ctx, "fullscreen", n)
        self._fullscreen(ctx)
        self._say(ctx, "load", n)
        self._load(ctx, n)

    def _look(self):
        return self.detector.scan()

    def _front(self, ctx) -> None:
        """A rejoin takes the front without waiting for you to be idle: Roblox has just opened anyway."""
        for n in range(40):                     # a PC that is busy starting Roblox can take a while
            w = self.windows.find(fresh=True)
            if w is None:
                raise StepFailed("The Roblox window closed again")
            if self.windows.foreground() == w.hwnd:
                ctx.engine.lease.window = w
                return
            (self.windows.push if n % 6 == 5 and hasattr(self.windows, "push") else self.windows.focus)(w.hwnd)
            ctx.sleep(0.5)
        raise StepFailed("Windows would not bring Roblox to the front")

    def _fullscreen(self, ctx) -> None:
        """F11 until the window covers its monitor. A monitor that is not 1920x1080 is noted, not fought."""
        want = tuple(self.cfg.get("server.expect_size"))
        w = self.windows.find(fresh=True)
        monitor = self.windows.monitor_size(w.hwnd if w else None)
        if self.cfg.get("server.fullscreen"):
            for _ in range(2):
                w = self.windows.find(fresh=True)
                if w is None:
                    raise StepFailed("The Roblox window closed again")
                if w.borderless and w.size == monitor:
                    break
                self.tap(ctx, "f11")
                ctx.wait_for(lambda: self._covers(monitor), 4, 0.3)
            if not self._covers(monitor):
                log.warning("Roblox would not go fullscreen. Carrying on in a window")
        w = self.windows.find(fresh=True)
        if w is not None and w.size != want:
            log.warning("Roblox is %dx%d, not %dx%d (monitor %dx%d). If clicks miss, use step 3 "
                        "under Troubleshooting, Screen", *w.size, *want, *monitor)
        if w is not None:
            ctx.engine.lease.window = w

    def _covers(self, monitor) -> bool:
        w = self.windows.find(fresh=True)
        return w is not None and w.borderless and w.size == monitor

    def _load(self, ctx, n: int) -> None:
        """Until the title screen shows its Start button, or we are already in the game."""
        end = ctx.clock.now() + float(self.cfg.get("server.load_timeout_s"))
        presses = sized = 0
        while ctx.clock.now() < end:
            snap = self._look()
            if snap.window is None and not self.system.client_running():
                raise StepFailed("Roblox closed while loading")
            if snap.trouble:
                raise StepFailed(snap.trouble)
            if self._not_full(snap) and sized < 2:          # it opens over the whole screen, then falls back to a window
                sized += 1
                self._front(ctx)
                self._fullscreen(ctx)
                continue
            if snap.start_at is not None:
                if presses == START_PRESSES:
                    raise StepFailed("Start was pressed but the game did not begin. Take its picture again under Troubleshooting, Screen")
                self._say(ctx, "start", n)
                self._front(ctx)
                self.click(ctx, snap.window, snap.start_at)
                presses += 1
                ctx.sleep(4.0)
                continue
            if snap.screen == "in_game":
                self._say(ctx, "hud", n)
                if self._playing(ctx):
                    ctx.sleep(3.0)
                    return
            ctx.sleep(1.0)
        raise StepFailed("The game did not finish loading in time")

    def _not_full(self, snap) -> bool:
        w = snap.window
        return (bool(self.cfg.get("server.fullscreen")) and w is not None and not w.borderless and not w.minimized
                and self.detector.tail.connection == "joined")

    def _playing(self, ctx) -> bool:
        """In the game for real: the HUD sample matches, or (with no sample) the log says so and Start stays away."""
        def sure():
            snap = self._look()
            if snap.start_at is not None or snap.screen != "in_game":
                return "no"
            frame = self.detector.frame()
            if self.detector.matcher.has("hud"):
                return "yes" if frame is not None and self.detector.hud_up(frame) else None
            return "yes" if self.detector.tail.aura else None
        got = ctx.wait_for(sure, HUD_WAIT_S if self.detector.matcher.has("hud") else 20, 1.0)
        if got is None and not self.detector.matcher.has("hud"):
            return True                     # some clients never log an aura after Start: Start is gone, so go on
        return got == "yes"

    # ---------------------------------------------------------------- input, through the guard like everything else
    def tap(self, ctx, key: str) -> None:
        with ctx.guard.holding(ctx.token, key):
            ctx.sleep(0.08)

    def click(self, ctx, window, at: tuple[float, float]) -> None:
        x, y, w, h = window.rect
        px, py = round(x + at[0] * w), round(y + at[1] * h)
        glide(ctx, (px, py), bool(self.cfg.get("input.smooth_cursor")))
        ctx.sleep(0.12)
        with ctx.guard.dragging(ctx.token, "left"):
            ctx.sleep(0.06)
