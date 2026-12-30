"""A routine decides when it has something to do (plan) and does it (run). The engine owns everything in between."""
from __future__ import annotations

from ..core.tasks import Task


class Routine:
    key = ""
    title = ""
    priority = 50
    switch = ""                 # config key of its on/off switch
    retry_s = 300.0             # after giving up
    urgent = False              # planned by the monitor too, and may interrupt a running step
    moves = True                # walks away from the fishing spot

    def __init__(self):
        self.next_at = 0.0

    # ---------------------------------------------------------------- asked by the engine
    def enabled(self, cfg) -> bool:
        return bool(cfg.get(self.switch))

    def missing(self, engine) -> str:
        """What stops it from running at all, in words for the user, or ''."""
        return ""

    def plan(self, engine, now: float) -> Task | None:
        return self.task() if now >= self.next_at else None

    def run(self, ctx) -> None:
        raise NotImplementedError

    def reset(self, engine, now: float) -> None:
        self.next_at = now + self.first_s(engine.cfg)

    def rejoined(self, engine, now: float) -> None:
        return None

    def done(self, engine, now: float) -> None:
        self.next_at = now + self.every_s(engine.cfg)

    def failed(self, engine, now: float) -> None:
        self.next_at = now + self.retry_s

    # ---------------------------------------------------------------- filled in by each routine
    def first_s(self, cfg) -> float:
        return 0.0

    def every_s(self, cfg) -> float:
        return 60.0

    def task(self, title: str = "", **more) -> Task:
        def run(ctx):
            try:
                self.run(ctx)
            finally:
                if self.moves:
                    ctx.world.moved()
        return Task(self.key, title or self.title, run, self.priority, **more)


def needs_ocr(engine, what: str) -> str:
    return "" if engine.services.ocr.available else f"{what} needs the text reader. Turn on 'Read words on the screen' under Troubleshooting, Screen. If it's on already, install FouMacro again"
