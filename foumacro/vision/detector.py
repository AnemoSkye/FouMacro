"""One look at the game: window, connection, what screen is up, and anything new in the log. Sends no input."""
from __future__ import annotations

import collections
import logging
import re
from dataclasses import dataclass, field

import numpy as np

from ..core import performance
from . import looks
from .capture import View, crop
from .ocr import has
from .robloxlog import LogTail

log = logging.getLogger("foumacro.vision")
GONE_S = 12.0           # no window this long: closed, not just redrawing
HUNG_S = 120.0
CHAT_AGAIN_S = 45.0      # the chat is read again after this long even if it looks the same
MERCHANTS = ("Mari", "Jester", "Rin")
_ARRIVED = re.compile(r"(?<![a-z])(mari|jester|rin)\W*(?:has\W*)?ar+iv")


@dataclass
class Snapshot:
    at: float = 0.0
    window: object = None
    screen: str = "closed"              # closed, loading, title, in_game or disconnected
    trouble: str = ""                   # why a rejoin is needed
    events: list = field(default_factory=list)
    small: np.ndarray | None = None     # for the watchdog
    key: tuple = ()                     # changes when the detected state changes
    scan_ms: float = 0.0
    fps: float = 0.0
    start_at: tuple[float, float] | None = None     # the Start button's middle, as fractions
    matches: dict = field(default_factory=dict)


def merchant_in(text: str) -> str | None:
    """The merchant a chat line says has arrived."""
    m = _ARRIVED.search(text.lower().replace("0", "o"))
    return m.group(1).title() if m else None


class Detector:
    def __init__(self, cfg, clock, windows, frames, points, matcher, ocr, tail: LogTail | None = None, cache=None):
        self.cfg, self.clock = cfg, clock
        self.windows, self.frames, self.points, self.matcher, self.ocr = windows, frames, points, matcher, ocr
        self.tail = tail if tail is not None else LogTail()
        self.cache = cache                          # MerchantCache, read only
        self._seen_window = -1e9
        self._hung_since = None
        self._blind = False
        self._times = collections.deque(maxlen=20)
        self._chat_at = self._chat_read_at = 0.0
        self._chat_seen: np.ndarray | None = None
        self._chat_last: dict[str, float] = {}
        self._disconnect_looks = 0
        self.last = Snapshot()

    @property
    def blind(self) -> bool:
        """Roblox is covered, minimised, loading or gone: there is little to see, so look less often."""
        return self._blind

    def scan(self, world=None, running: bool = False, watch: bool = True) -> Snapshot:
        """`watch`: a step is running, so the watchdog wants a picture. Without one only a few parts are copied."""
        t0 = self.clock.now()
        snap = Snapshot(at=t0, events=self.tail.poll())
        snap.window = w = self.windows.find()
        frame = front = None
        if w is not None:
            self._seen_window = t0
            if not w.minimized and w.size[0] > 0:
                # Behind another window there is nothing of Roblox to see: then only its log counts, and that is free
                front = self.windows.foreground() == w.hwnd
                frame = None if not front else self._grab(w) if running and watch else self.view(w)
        if front and frame is not None:
            if running and watch:               # the watchdog wants the whole picture, nobody else does
                snap.small = looks.small_grey(frame)
            self._read_screen(snap, frame, world, running)
        elif front is False:
            self._disconnect_looks = 0
            snap.screen = "in_game" if self.tail.connection == "joined" and not self.tail.in_menu else "loading"
        elif w is not None:
            snap.screen = "in_game" if self.tail.connection == "joined" else "loading"
        snap.trouble = self._trouble(snap, t0)
        if snap.trouble and w is not None:
            snap.screen = "disconnected"
        if running and self.cache is not None and self.cfg.get("merchant.enabled") and self.cfg.get("merchant.from_cache"):
            snap.events += [{"kind": "merchant", "name": n, "how": "its model loaded"} for n in self.cache.poll()]
        snap.key = (snap.screen, world.biome if world else "", world.aura if world else "")
        self._blind = not front or snap.screen == "loading"
        self._times.append(t0)
        if len(self._times) > 1 and self._times[-1] > self._times[0]:
            snap.fps = (len(self._times) - 1) / (self._times[-1] - self._times[0])
        snap.scan_ms = (self.clock.now() - t0) * 1000
        self.last = snap
        return snap

    def frame(self) -> np.ndarray | None:
        """The whole Roblox window now, or None."""
        w = self.windows.find()
        return None if w is None or w.minimized else self._grab(w)

    def view(self, w=None) -> View | None:
        """The window without copying it: for looks at a few parts of it."""
        w = w or self.windows.find()
        return None if w is None or w.minimized else View(self.frames, w)

    def _grab(self, w) -> np.ndarray | None:
        try:
            return self.frames.client(w)
        except Exception as e:
            log.debug("screen grab failed: %s", e)
            return None

    # ---------------------------------------------------------------- the screen
    def _read_screen(self, snap: Snapshot, frame, world, running: bool) -> None:
        self._disconnect_looks = self._disconnect_looks + 1 if self._disconnected(frame) else 0
        snap.start_at = self.find_start(frame)
        if snap.start_at is not None:
            snap.screen = "title"
        elif self.tail.connection == "joined" and not self.tail.in_menu or self.hud_up(frame):
            snap.screen = "in_game"
        else:
            snap.screen = "loading"
        source = self.cfg.get("vision.biome_source")
        if running and source in ("template", "both") and snap.screen == "in_game":
            name = self._biome_by_banner(frame)
            if name and not any(e["kind"] == "biome" for e in snap.events):
                snap.events.append({"kind": "biome", "name": name})
        if running and snap.screen == "in_game" and self.cfg.get("merchant.enabled") and self.cfg.get("merchant.from_chat"):
            snap.events += self._chat(frame)

    def find_start(self, frame: np.ndarray) -> tuple[float, float] | None:
        """The Start / Play button: your sample if there is one, else its green lettering."""
        if self.matcher.has("start"):
            m = self.matcher.seen("start", frame, scales=(0.95, 1.0, 1.05))
            if m:
                return m.x, m.y
        roi = self.points.get("title.start")
        above = roi.y - 2.5 * roi.h
        if looks.play_button(crop(frame, roi)) and (above < 0 or not looks.play_button(
                crop(frame, type(roi)(roi.x, above, roi.w, roi.h)))):       # grass is green above as well
            return roi.centre
        if self.tail.aura and not self.tail.in_menu:        # playing already: something blue down there is something else
            return None
        h, w = frame.shape[:2]
        return looks.play_word(crop(frame, type(roi)(*looks.PLAY_WORD)), w, h)

    def hud_up(self, frame: np.ndarray) -> bool:
        return self.matcher.has("hud") and self.matcher.seen("hud", frame) is not None

    def _disconnected(self, frame: np.ndarray) -> bool:
        if self.matcher.has("disconnect") and self.matcher.seen("disconnect", frame, scales=(0.9, 1.0, 1.1)):
            return True
        return False

    def _biome_by_banner(self, frame: np.ndarray) -> str | None:
        roi = self.points.get("biome.banner").grown(0.02)
        best, score = None, float(self.cfg.get("vision.threshold"))
        for name in self.matcher.biomes():
            m = self.matcher.match(f"biome_{name.lower().replace(' ', '_')}.png", frame, roi)
            if m and m.score >= score:
                best, score = name, m.score
        return best

    def _chat(self, frame: np.ndarray) -> list[dict]:
        now = self.clock.now()
        if not self.ocr.available or now - self._chat_at < performance.mode(self.cfg).chat_s:
            return []
        self._chat_at = now
        img = crop(frame, self.points.get("chat.area"))
        if not self._chat_is_new(img, now):
            return []
        out = []
        for line in self.ocr.read(img, quick=True)[-4:]:
            who = merchant_in(line.text)
            if who and now - self._chat_last.get(who, -1e9) > 180:
                self._chat_last[who] = now
                out.append({"kind": "merchant", "name": who, "how": "chat"})
        return out

    def _chat_is_new(self, img: np.ndarray, now: float) -> bool:
        """Has a line been added since the last read? Reading is the slowest thing FouMacro does, comparing is not."""
        ink = img.max(-1) > 200                             # letters are bright, some of them coloured
        if float(ink.mean()) < 0.003:
            self._chat_seen = None
            return False                                    # nothing written there
        old, self._chat_seen = self._chat_seen, ink
        same = (old is not None and old.shape == ink.shape
                and float((old != ink).sum()) < 0.05 * float((old | ink).sum()))
        if same and now - self._chat_read_at < CHAT_AGAIN_S:
            return False
        self._chat_read_at = now
        return True

    # ---------------------------------------------------------------- trouble
    def _trouble(self, snap: Snapshot, now: float) -> str:
        w = snap.window
        if w is None:
            return "" if now - self._seen_window < GONE_S else "Roblox closed"
        if self._disconnect_looks >= 2:
            return "Disconnected (message on screen)"
        if self.tail.connection == "lost":
            return f"Disconnected ({self.tail.why})"
        hung = getattr(self.windows, "hung", lambda h: False)(w.hwnd)
        self._hung_since = (self._hung_since or now) if hung else None
        if hung and now - self._hung_since >= HUNG_S:
            return "Roblox is not responding"
        return ""

    def text(self, key: str, scale: float = 1.0) -> str:
        """Read one named region now."""
        f = self.frame()
        return "" if f is None else self.ocr.text(crop(f, self.points.get(key)), scale)

    def shows(self, key: str, *words: str) -> bool:
        return has(self.text(key), *words)
