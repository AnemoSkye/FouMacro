"""The same engine on real threads and a real clock, for the waits that the pretend clock can't check."""
import threading
import time

import pytest

from foumacro.core.clock import Clock
from foumacro.core.state import State
from foumacro.input.cursor import glide

from .fakes import Script


def threaded(rig, *routines):
    r = rig(*routines)
    real = Clock()
    r.clock.now, r.clock.wall, r.clock.sleep, r.clock.wait = real.now, real.wall, real.sleep, real.wait
    return r


def until(true, seconds=5.0):
    end = time.perf_counter() + seconds
    while not true():
        assert time.perf_counter() < end, "it took too long"
        time.sleep(0.002)


def test_waits_are_exact_and_a_stop_ends_them_at_once(rig):
    took, busy, ended = [], threading.Event(), []

    def body(ctx):
        for s in (0.005, 0.03, 0.12, 0.3):
            t = time.perf_counter()
            ctx.sleep(s)
            took.append(time.perf_counter() - t - s)
        busy.set()
        try:
            with ctx.guard.holding(ctx.token, "w"):
                ctx.sleep(60)
        finally:
            ended.append(time.perf_counter())
    r = threaded(rig, Script(body=body))
    try:
        assert r.engine.start()
        assert busy.wait(5)
        assert max(took) < 0.02 and min(took) >= 0          # walks depend on it
        time.sleep(0.05)
        t = time.perf_counter()
        r.engine.pause()
        until(lambda: ended)
        assert ended[0] - t < 0.1 and r.left_down() == []
        t = time.perf_counter()
        r.engine.resume()
        until(lambda: r.engine.queue.active)
        assert time.perf_counter() - t < 0.5                # woken, not found out at the next look
    finally:
        r.engine.kill()
    assert r.engine.state is State.KILLED and r.left_down() == []


def test_an_idle_worker_starts_new_work_right_away(rig):
    ran = threading.Event()
    r = threaded(rig, Script(body=lambda ctx: ran.set()))
    job = r.engine.routines[0]
    job.wanted = False
    try:
        r.engine.start()
        time.sleep(0.3)
        job.wanted = True
        r.engine._plan()
        assert ran.wait(0.3)
    finally:
        r.engine.kill()


def test_a_glide_across_the_screen_is_quick_and_even(rig):
    took = []

    def body(ctx):
        t = time.perf_counter()
        glide(ctx, (1800, 1000))
        took.append(time.perf_counter() - t)
    r = threaded(rig, Script(body=body))
    try:
        r.engine.start()
        until(lambda: took)
    finally:
        r.engine.kill()
    assert took[0] == pytest.approx(0.34, abs=0.08) and r.sent("move")[-1] == (1800, 1000)
