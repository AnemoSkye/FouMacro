"""Pictures of the screen, as RGB arrays."""
from __future__ import annotations

import threading

import numpy as np

from ..core.profiler import span


class ScreenFrames:
    """mss keeps its handles per thread, so each thread gets its own."""

    def __init__(self):
        self._local = threading.local()

    def grab(self, box: tuple[int, int, int, int]) -> np.ndarray:
        """Screen pixels (left, top, right, bottom)."""
        import mss
        if getattr(self._local, "mss", None) is None:
            maker = getattr(mss, "MSS", None) or mss.mss
            self._local.mss = maker()
        left, top, right, bottom = box
        with span("Copying the screen"):
            shot = self._local.mss.grab({"left": left, "top": top, "width": right - left, "height": bottom - top})
        return np.frombuffer(shot.bgra, np.uint8).reshape(shot.height, shot.width, 4)[:, :, 2::-1]

    def client(self, window) -> np.ndarray:
        x, y, w, h = window.rect
        return self.grab((x, y, x + w, y + h))


class View:
    """The game window as it is now, of which only the asked-for parts are copied off the screen. A whole 1920x1080
    picture is 8 MB, and most looks need a hundredth of that. Goes anywhere a frame goes that is only cropped."""

    def __init__(self, frames, window):
        self.frames, self.window = frames, window
        self.shape = (window.size[1], window.size[0], 3)

    def part(self, roi) -> np.ndarray:
        x, y = self.window.rect[:2]
        left, top, right, bottom = roi.pixels(self.window.size)
        return self.frames.grab((x + left, y + top, x + right, y + bottom))


def crop(frame, roi) -> np.ndarray:
    if isinstance(frame, View):
        return frame.part(roi)
    h, w = frame.shape[:2]
    left, top, right, bottom = roi.pixels((w, h))
    return frame[top:bottom, left:right]


def png(rgb: np.ndarray) -> bytes:
    import cv2
    ok, data = cv2.imencode(".png", cv2.cvtColor(np.ascontiguousarray(rgb), cv2.COLOR_RGB2BGR))
    if not ok:
        raise ValueError("picture could not be encoded")
    return data.tobytes()
