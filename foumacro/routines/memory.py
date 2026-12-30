"""Memory Match: 20 cards, 10 pairs, 10 chances. Remembers every card it has seen."""
from __future__ import annotations

import logging
import re

import cv2
import numpy as np

from ..core.errors import StepFailed
from ..vision.ocr import has
from .base import Routine, needs_ocr
from .game import Game

log = logging.getLogger("foumacro.routines")

COLS, ROWS, SIZE = 5, 4, 64
CHANCES = 10
CHANGED = 40                # a pixel this different has changed
BACK = 0.03                 # share of changed pixels that still counts as the card's back
ALIKE = 0.05                # ... as the same reward


def small(img: np.ndarray) -> np.ndarray:
    return cv2.GaussianBlur(cv2.resize(np.ascontiguousarray(img), (SIZE, SIZE), interpolation=cv2.INTER_AREA), (5, 5), 0)


def moved(a: np.ndarray, b: np.ndarray) -> float:
    return float((cv2.absdiff(a, b).max(axis=2) > CHANGED).mean())


def alike(a: np.ndarray, b: np.ndarray) -> float:
    """Changed share between two faces, at the best one-pixel slide (cards sit at fractions of a pixel)."""
    h, w = a.shape[:2]
    return min(moved(a[max(0, y):h + min(0, y), max(0, x):w + min(0, x)],
                     b[max(0, -y):h + min(0, -y), max(0, -x):w + min(0, -x)]) for y in (-1, 0, 1) for x in (-1, 0, 1))


class Memory:
    """What has been seen, and which two cards to turn next. No game in here, so it can be played in a test."""

    def __init__(self, cards: int = COLS * ROWS):
        self.cards = cards
        self.faces: dict[int, np.ndarray] = {}
        self.done: set[int] = set()
        self.not_pairs: set[frozenset] = set()

    def twin(self, i: int, face: np.ndarray) -> int | None:
        best, score = None, ALIKE
        for k, f in self.faces.items():
            if k == i or k in self.done or frozenset((i, k)) in self.not_pairs:
                continue
            d = alike(f, face)
            if d < score:
                best, score = k, d
        return best

    def known_pair(self) -> tuple[int, int] | None:
        for i, face in self.faces.items():
            if i not in self.done:
                k = self.twin(i, face)
                if k is not None:
                    return i, k
        return None

    def unseen(self, but: int | None = None) -> int | None:
        return next((i for i in range(self.cards) if i not in self.faces and i not in self.done and i != but), None)

    def first(self) -> int | None:
        i = self.unseen()
        return i if i is not None else next((k for k in range(self.cards) if k not in self.done), None)

    def second(self, i: int, face: np.ndarray) -> int | None:
        """The remembered twin of the card just turned, else a card not seen yet."""
        k = self.twin(i, face)
        if k is None:
            k = self.unseen(but=i)
        return k if k is not None else next((c for c in range(self.cards) if c not in self.done and c != i), None)

    def result(self, i: int, k: int, fi, fk, matched: bool) -> None:
        if matched:
            self.done |= {i, k}
            return
        for n, f in ((i, fi), (k, fk)):
            if f is not None:
                self.faces[n] = f
        self.not_pairs.add(frozenset((i, k)))


def wait_left(text: str) -> float | None:
    """'Available after 05h 12m' -> seconds."""
    t = re.sub(r"(?<=\d)o|o(?=\d)", "0", text.lower())
    return float(sum(int(n) * {"h": 3600, "m": 60, "s": 1}[u] for n, u in re.findall(r"(\d+)\s*([hms])", t))) or None


class MemoryMatch(Routine):
    key, title, priority, switch = "memory", "Memory Match", 55, "memory.enabled"
    EVERY_S = 12 * 3600.0
    retry_s = 1800.0

    def __init__(self):
        super().__init__()
        self.wait_s = self.EVERY_S

    def missing(self, engine):
        return needs_ocr(engine, "Memory Match")

    def every_s(self, cfg):
        return self.wait_s + 60

    def run(self, ctx) -> None:
        g = Game(ctx)
        g.go("memory", bool(ctx.cfg.get("fishing.vip")))
        ctx.step("Opening Memory Match")
        label = lambda: g.read("memory.start", 2)
        up = lambda: has(label(), "start memory", "available")
        for _ in range(2):
            g.interact()
            if ctx.wait_for(up, 3, 0.4):
                break
        else:
            if not g.feel_for(up):
                raise StepFailed("The Memory Match stand wasn't where the walk ended")
        text = label()
        if not has(text, "start memory"):
            self.wait_s = wait_left(text) or 3600.0
            g.click("memory.start_close", 0.4)
            log.info("Memory Match is ready again in %d min", self.wait_s // 60)
            return
        ctx.sleep(2)
        g.click("memory.start", 1.0)
        pairs = self.play(g)
        self.wait_s = self.EVERY_S
        log.info("Memory Match: %d of 10 pairs", pairs)
        ctx.engine.bus.emit("count", name="Memory Match pairs", n=pairs)
        if ctx.wait_for(lambda: has(g.read("memory.close", 2), "close"), 12, 0.5):
            g.click("memory.close", 0.6)

    # ---------------------------------------------------------------- the board
    def card(self, g: Game, i: int):
        """Inside of card i, counted down the columns."""
        c, r = divmod(i, ROWS)
        return g.roi("memory.cards").part((c + 0.12) * 0.199, (r + 0.12) * 0.25, 0.76 * 0.199, 0.76 * 0.25)

    def play(self, g: Game) -> int:
        ctx = g.ctx
        ctx.step("Playing Memory Match")
        look = lambda i: small(g.grab(self.card(g, i)))

        def dealt():
            cards = [look(i) for i in range(COLS * ROWS)]
            back = np.median(np.array(cards), axis=0).astype(np.uint8)
            return back if all(moved(c, back) < BACK for c in cards) else None
        back = ctx.wait_for(dealt, 12, 0.5)
        if back is None:
            raise StepFailed("The cards did not show")

        def turn(i: int):
            """Click a card and return its face once it holds still, or None if it did not turn."""
            for _ in range(3):
                g.click(self.card(g, i), 0.1)
                if ctx.wait_for(lambda: moved(look(i), back) >= BACK, 2.5, 0.1):
                    ctx.sleep(0.75)                 # a white flash fades first
                    last = look(i)
                    for _ in range(12):
                        ctx.sleep(0.1)
                        now = look(i)
                        if moved(now, last) < 0.01:
                            return now
                        last = now
                    return last
            return None
        m = Memory()
        for _ in range(CHANCES):
            pair = m.known_pair()
            a = pair[0] if pair else m.first()
            if a is None:
                break
            fa = turn(a)
            if fa is None:
                raise StepFailed("A card did not turn")
            b = pair[1] if pair else m.second(a, fa)
            if b is None:
                break
            fb = turn(b)
            # a wrong pair turns back; a right one stays up (under a green cover)
            back_down = ctx.wait_for(lambda: moved(look(a), back) < BACK and moved(look(b), back) < BACK, 3.0, 0.2)
            m.result(a, b, fa, fb, not back_down)
            if len(m.done) == m.cards:
                break
        return len(m.done) // 2
