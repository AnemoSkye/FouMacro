"""Reading text. RapidOCR runs on this PC with models that come inside its package, so nothing is downloaded or sent.

The game's font makes a look like o, and I like l or 1. `fold` makes the look-alikes one before anything is compared.
"""
from __future__ import annotations

import difflib
import importlib.util
import logging
import re
import threading
import time
from dataclasses import dataclass

import cv2
import numpy as np

from ..core import performance
from ..core.profiler import span

log = logging.getLogger("foumacro.ocr")
_FOLD = str.maketrans("aq0l1|!5", "oooiiiis")


@dataclass(frozen=True)
class Line:
    text: str
    x: float                # middle, in pixels of the picture that was read
    y: float
    left: float = 0.0
    right: float = 0.0


def fold(text: str) -> str:
    s = (text or "").lower().replace("rn", "m").replace("vv", "w").translate(_FOLD)
    return re.sub(r"[^a-z0-9]", "", s)


def has(text: str, *words: str, cutoff: float = 0.8) -> bool:
    """Does any of `words` show in the read text? 5+ letters may be a near miss."""
    t = fold(text)
    return any(_has(t, fold(w), cutoff) for w in words)


def _has(t: str, w: str, cutoff: float) -> bool:
    if not w or w in t:
        return bool(w)
    if len(w) < 5:
        return False
    m = difflib.SequenceMatcher(b=w, autojunk=False)
    for n in (len(w) - 1, len(w), len(w) + 1):
        for i in range(max(1, len(t) - n + 1)):
            m.set_seq1(t[i:i + n])
            if m.ratio() >= cutoff:
                return True
    return False


def is_name(read: str, name: str) -> bool:
    """The whole name and nothing else. A longer or shorter one (II for I, 'One-time ...') never passes."""
    a, b = fold(read), fold(name)
    return bool(b) and len(a) == len(b) and sum(x != y for x, y in zip(a, b)) <= (len(b) >= 8)


def landed(read: str, name: str) -> bool:
    """Is `name` what the search box holds? A long name is cut off there, so a good part of it will do."""
    f = fold(read)
    return has(read, name) or (len(f) >= 5 and _has(fold(name), f, 0.8))


def nearly(read: str, name: str, cutoff: float = 0.75) -> bool:
    """`name` with a few letters misread. Never for names that differ by a numeral, such as Potion I and II."""
    if re.search(r"\sI{1,3}$", name):
        return False
    a, b = fold(read), fold(name)
    return abs(len(a) - len(b)) <= 3 and difflib.SequenceMatcher(None, a, b, autojunk=False).ratio() >= cutoff


def closest(read: str, names, cutoff: float = 0.82) -> str | None:
    """Which of `names` was read. A numeral must match: I, II and III are different potions."""
    whole = [n for n in names if is_name(read, n)]
    if len(whole) == 1:
        return whole[0]
    f = fold(read)
    if not f:
        return None
    scored = sorted(((difflib.SequenceMatcher(None, f, fold(n), autojunk=False).ratio(), n) for n in names), reverse=True)
    if not scored or scored[0][0] < cutoff:
        return None
    best = scored[0][1]
    tail = re.search(r"\s(I{1,3})$", best)
    if tail:                                    # the numeral must have been read as such
        ones = re.search(r"i*$", f).group()
        if len(ones) != len(tail.group(1)):
            family = [n for n in names if re.sub(r"\sI{1,3}$", "", n) == best[:tail.start()] and n.endswith(" " + "I" * len(ones))]
            return family[0] if ones and family else None
    if len(scored) > 1 and scored[0][0] - scored[1][0] < 0.03 and not is_name(read, best):
        return None                             # too close to call
    return best


def number(text: str) -> float | None:
    """'12.3k' -> 12300, '1,250' -> 1250."""
    m = re.search(r"(\d[\d,.]*)\s*([kmb]?)", (text or "").lower().replace("o", "0"))
    if not m:
        return None
    digits = m.group(1).rstrip(".,")
    if not re.fullmatch(r"\d{1,3}(,\d{3})+|\d+(\.\d+)?", digits):
        return None
    return float(digits.replace(",", "")) * {"": 1, "k": 1e3, "m": 1e6, "b": 1e9}[m.group(2)]


def reading_order(lines: list[Line], heights: list[float]) -> list[Line]:
    """Top to bottom, and left to right within a row. Pieces of one row are often read a few pixels apart in height."""
    out, row, row_y = [], [], 0.0
    for q, h in sorted(zip(lines, heights), key=lambda p: p[0].y):
        if row and q.y - row_y > 0.5 * h:
            out += sorted(row, key=lambda r: r.x)
            row = []
        if not row:
            row_y = q.y
        row.append(q)
    return out + sorted(row, key=lambda r: r.x)


class Ocr:
    def __init__(self, cfg):
        self.cfg = cfg
        self._engine = None
        self._threads = 0
        self._used_at = 0.0
        self._lock = threading.Lock()
        self._installed = importlib.util.find_spec("rapidocr_onnxruntime") is not None

    @property
    def available(self) -> bool:
        return self._installed and bool(self.cfg.get("vision.ocr"))

    @property
    def loaded(self) -> bool:
        return self._engine is not None

    def rest(self) -> None:
        """Give its memory back after a while without anything to read. It loads again in under a second."""
        if self._engine is not None and time.monotonic() - self._used_at > performance.mode(self.cfg).idle_free_s \
                and self._lock.acquire(blocking=False):
            try:
                self._engine = None
            finally:
                self._lock.release()
            performance.give_back()

    def _load(self) -> None:
        import onnxruntime
        from rapidocr_onnxruntime import RapidOCR
        from rapidocr_onnxruntime.utils.infer_engine import OrtInferSession
        onnxruntime.disable_telemetry_events()      # its Windows build reports usage to Microsoft by default
        plain = OrtInferSession._init_sess_opts

        def calm(config):
            """Its threads normally spin between two tasks, which burns processor time to win a few milliseconds."""
            opts = plain(config)
            opts.add_session_config_entry("session.intra_op.allow_spinning", "0")
            opts.add_session_config_entry("session.inter_op.allow_spinning", "0")
            return opts
        self._threads = performance.mode(self.cfg).threads
        OrtInferSession._init_sess_opts = staticmethod(calm)
        try:
            self._engine = RapidOCR(intra_op_num_threads=self._threads)
        finally:
            OrtInferSession._init_sess_opts = staticmethod(plain)

    def read(self, rgb: np.ndarray, scale: float = 1.0, quick: bool = False) -> list[Line]:
        """Text lines, top to bottom. Empty when OCR is off or missing. `quick` looks for them at the picture's own size
        instead of enlarging it: under half the work, for text that is large and clear."""
        if not self.available or rgb is None or rgb.size == 0:
            return []
        img = np.ascontiguousarray(rgb[..., ::-1])
        if scale != 1.0:
            img = cv2.resize(img, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)
        img = cv2.copyMakeBorder(img, 8, 8, 8, 8, cv2.BORDER_REPLICATE)      # text on the edge reads in pieces
        with self._lock:
            if self._engine is None or self._threads != performance.mode(self.cfg).threads:
                self._load()
            self._used_at = time.monotonic()
            self._engine.text_det.limit_side_len = max(32, min(320, *img.shape[:2])) if quick else 736
            try:
                with span("Reading words"):
                    result, _ = self._engine(img, use_cls=False)
            except Exception as e:
                log.warning("Reading text failed: %s", e)
                self._engine = None
                return []
        out = []
        for box, text, _ in result or []:
            xs, ys = [p[0] - 8 for p in box], [p[1] - 8 for p in box]
            out.append(Line(text, sum(xs) / 4 / scale, sum(ys) / 4 / scale, min(xs) / scale, max(xs) / scale))
        return reading_order(out, [(max(p[1] for p in box) - min(p[1] for p in box)) / scale for box, _, _ in result or []])

    def text(self, rgb: np.ndarray, scale: float = 1.0) -> str:
        return " ".join(q.text for q in self.read(rgb, scale))
