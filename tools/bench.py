"""How much of the PC FouMacro uses, measured against a stand-in for the game: a full screen picture with chat text in it.

    xvfb-run -s "-screen 0 1920x1080x24" python tools/bench.py [seconds] [light|balanced|quick]

Runs dry: no key or click is ever sent. Percentages are of one processor core.
"""
from __future__ import annotations

import os
import sys
import tempfile
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.environ.get("BENCH_ROOT") or str(Path(__file__).resolve().parents[1]))

import cv2  # noqa: E402
import numpy as np  # noqa: E402
import psutil  # noqa: E402

from foumacro.app import App  # noqa: E402
from foumacro.input.windows import NoWindows, Window  # noqa: E402
from foumacro.ui.main_window import MainWindow, make_qt  # noqa: E402

SECONDS = float(sys.argv[1]) if len(sys.argv) > 1 else 20


class OneWindow(NoWindows):
    def find(self, fresh=False):
        return Window(1, 1, "Roblox", (0, 0, 1920, 1080), True)

    def foreground(self):
        return 1

    def hung(self, _):
        return False


class Pictures:
    """Hands out parts of a moving picture, copying as much memory as a real screen grab does."""

    def __init__(self, points):
        r = np.random.default_rng(1)
        small = r.integers(20, 120, (68, 120, 3), np.uint8)
        self.pic = cv2.resize(small, (1920, 1080), interpolation=cv2.INTER_CUBIC)
        left, top, right, bottom = points.get("chat.area").pixels((1920, 1080))
        for i, t in enumerate(("[Merchant]: Welcome back", "Someone rolled a rare aura", "The weather is changing", "Good luck everyone")):
            cv2.putText(self.pic, t, (left + 12, top + 40 + i * 34), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (255, 255, 255), 2, cv2.LINE_AA)
        self.chat, self.busy, self.n, self.pixels = (left, top, right, bottom), False, 0, 0
        self.t = time.monotonic()

    def grab(self, box):
        left, top, right, bottom = box
        self.n += 1
        self.pixels += (right - left) * (bottom - top)
        if self.busy and time.monotonic() - self.t > 4:         # a new line: the others move up
            self.t = time.monotonic()
            a, b, c, d = self.chat
            self.pic[b:d - 34, a:c] = self.pic[b + 34:d, a:c].copy()
            cv2.putText(self.pic, f"Someone: hello number {self.n}", (a + 12, d - 20), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (255, 255, 255), 2)
        bgra = cv2.cvtColor(self.pic[top:bottom, left:right], cv2.COLOR_RGB2BGRA)
        return np.frombuffer(bytes(bgra.data), np.uint8).reshape(bottom - top, right - left, 4)[:, :, 2::-1]

    def client(self, w):
        x, y, wide, high = w.rect
        return self.grab((x, y, x + wide, y + high))

    def small(self, w, size):
        self.n += 1
        self.pixels += size[0] * size[1]
        return cv2.cvtColor(self.pic[::20, ::20], cv2.COLOR_RGB2GRAY)


def main() -> None:
    app = App(Path(tempfile.mkdtemp()))
    app.cfg.update({"input.dry_run": True, "setup_done": True, "anti_afk.enabled": False, "watchdog.enabled": True})
    if len(sys.argv) > 2:
        app.cfg.set("performance.mode", sys.argv[2])
    win = OneWindow()
    pics = Pictures(app.points)
    app.windows = app.engine.services.windows = app.detector.windows = win
    app.frames = app.engine.services.frames = app.detector.frames = pics
    app.detector.tail.connection = "joined"
    app.detector.tail.poll = lambda: []
    qt = make_qt()
    t0 = time.perf_counter()
    w = MainWindow(app)
    w.show()
    qt.processEvents()
    print(f"window built in {time.perf_counter() - t0:.2f} s")
    app.engine.start_monitor()
    me = psutil.Process()

    def measure(name, seconds=SECONDS):
        def wait(s):
            end = time.perf_counter() + s
            while time.perf_counter() < end:
                qt.processEvents()
                time.sleep(0.005)
        wait(6)
        c0, n0, p0, t = sum(me.cpu_times()[:2]), pics.n, pics.pixels, time.perf_counter()
        wait(seconds)
        dt = time.perf_counter() - t
        print(f"{name:34} {100 * (sum(me.cpu_times()[:2]) - c0) / dt:6.1f} % of a core   {(pics.pixels - p0) * 4 / dt / 1e6:6.1f} MB/s of screen"
              f"   {(pics.n - n0) / dt:5.1f} looks/s   {me.memory_info().rss / 1e6:5.0f} MB")
    measure("open, not started")
    app.engine.start()
    measure("running, reading the chat")
    pics.busy = True
    measure("running, a new line every 4 s")
    pics.busy = False
    app.cfg.set("merchant.from_chat", False)
    measure("running, chat off")
    w.showMinimized()
    measure("the same, minimised")
    from foumacro.core.token import CancelToken
    from foumacro.vision import looks
    icon, bar = (app.points.get(f"fishing.{k}") for k in ("icon", "catch_bar"))
    token, c0, t = CancelToken("x"), sum(me.cpu_times()[:2]), time.perf_counter()
    for _ in range(200):                            # the wait for a bite, as routines/fishing.py does it
        token.check() if hasattr(token, "check") else None
        looks.bite_level(pics.grab(win.find().box(icon)))
        looks.catch_bar(pics.grab(win.find().box(bar)))
        app.matcher.has("fishing_bite")
        time.sleep(0.05)
    dt = time.perf_counter() - t
    print(f"{'on top of that: waiting for a bite':34} {100 * (sum(me.cpu_times()[:2]) - c0) / dt:6.1f} % of a core")
    app.close()


if __name__ == "__main__":
    main()
