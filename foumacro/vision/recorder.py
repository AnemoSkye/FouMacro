"""Small pictures of what FouMacro did, for finding out what went wrong. Off unless you switch it on. The pictures stay in
your settings folder, only show Roblox while it is in front, and the oldest are thrown away."""
from __future__ import annotations

import logging
import re
import threading
import time
from pathlib import Path

from ..core import performance
from ..core.profiler import span

log = logging.getLogger("foumacro.recorder")
EVERY_S = 0.35
KEEP = 900                      # about five minutes, some 40 MB
SIZE = (960, 540)


class Recorder:
    def __init__(self, cfg, engine, windows, frames, folder: Path):
        self.cfg, self.engine, self.windows, self.frames, self.folder = cfg, engine, windows, frames, folder
        self._quit = threading.Event()
        self._thread = None

    def start(self) -> None:
        self._thread = threading.Thread(target=self._loop, name="recorder", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._quit.set()

    def _loop(self) -> None:
        performance.step_back()
        while not self._quit.wait(EVERY_S if self.cfg.get("record") and self.engine.machine.active else 2.0):
            try:
                with span("Recording pictures"):
                    self.shot()
            except Exception as e:
                log.warning("Recording paused: %s", e)
                self._quit.wait(10)

    def shot(self) -> Path | None:
        """One picture, if there is something to record."""
        if not (self.cfg.get("record") and self.engine.machine.active and self.engine.queue.active):
            return None
        w = self.windows.find()
        if w is None or w.minimized or self.windows.foreground() != w.hwnd:
            return None
        import cv2
        small = cv2.resize(self.frames.client(w), SIZE, interpolation=cv2.INTER_AREA)
        ok, data = cv2.imencode(".jpg", cv2.cvtColor(small, cv2.COLOR_RGB2BGR), [cv2.IMWRITE_JPEG_QUALITY, 75])
        if not ok:
            return None
        self.folder.mkdir(parents=True, exist_ok=True)
        now = time.time()
        step = re.sub(r"\W+", "-", self.engine.step_name or self.engine.phase).strip("-")[:40]
        path = self.folder / f"{time.strftime('%H%M%S', time.localtime(now))}-{int(now * 100) % 100:02d} {step}.jpg"
        path.write_bytes(data.tobytes())
        for old in sorted(self.folder.glob("*.jpg"), key=lambda p: p.stat().st_mtime)[:-KEEP]:
            old.unlink(missing_ok=True)
        return path
