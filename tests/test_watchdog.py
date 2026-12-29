import numpy as np

from foumacro.core.clock import FakeClock
from foumacro.core.state import State
from foumacro.core.watchdog import Watchdog

from .fakes import Script


def test_only_a_changing_picture_or_state_is_progress():
    c = FakeClock()
    w = Watchdog(c, 30)
    still = np.zeros((54, 96), np.uint8)
    w.feed(still, "a")
    w.arm()
    for _ in range(29):
        c.advance(1)
        w.feed(still, "a")
    assert not w.stalled()
    c.advance(2)
    assert w.stalled()
    w.feed(still, "b")
    assert not w.stalled()
    c.advance(31)
    w.feed(still + 90, "b")
    assert not w.stalled()


def test_noise_below_the_limit_is_not_progress():
    c = FakeClock()
    w = Watchdog(c, 10, diff=0.6)
    base = np.full((54, 96), 100, np.uint8)
    w.feed(base, "a")
    w.arm()
    c.advance(11)
    speck = base.copy()
    speck[0, :20] += 40                 # a blinking caret, say
    w.feed(speck, "a")
    assert w.stalled()


def test_not_armed_never_stalls_and_allow_extends():
    c = FakeClock()
    w = Watchdog(c, 10)
    c.advance(100)
    assert not w.stalled()
    w.arm()
    w.allow(30)
    c.advance(39)
    assert not w.stalled()
    c.advance(2)
    assert w.stalled()


def _stuck(ctx):
    ctx.guard.down(ctx.token, "w")
    ctx.sleep(10_000)


def _watched(r):
    """The monitor thread's part, about twice a second of fake time."""
    last = [0.0]

    def tick(t):
        if r.engine.queue.active and t - last[0] >= 0.5:
            last[0] = t
            r.engine.monitor_tick()
    r.clock.on_sleep = tick


def test_stall_releases_recovers_and_requeues_once(rig):
    job = Script(body=_stuck)
    r = rig(job).start()
    _watched(r)
    began = r.clock.now()
    r.run()
    assert 20 <= r.clock.now() - began <= 45
    assert r.recovery.levels == [1]
    assert r.left_down() == []
    assert r.engine.state is State.RUNNING
    assert [t.key for t in r.engine.queue.waiting()] == ["job"]
    r.run(5)                            # waiting out its back-off: planning again must not stack a second copy
    assert len(r.engine.queue) == 1 and job.runs == 1


def test_recovery_escalates_then_rejoins(rig):
    job = Script(body=_stuck, every=0)
    job.retry_s = 0
    r = rig(job).start()
    r.cfg.set("watchdog.max_recoveries", 2)
    r.engine.reconnected = []
    r.reconnector.run = lambda ctx, why: r.engine.reconnected.append(why)
    _watched(r)
    end = r.clock.now() + 600
    while r.clock.now() < end and not r.engine.reconnected:
        r.engine.step()
    assert r.recovery.levels == [1, 2]
    assert "stayed stuck" in r.engine.reconnected[0]
    assert r.engine.state is State.RUNNING


def test_a_lively_screen_is_left_alone(rig):
    job = Script(body=lambda ctx: ctx.sleep(120))
    r = rig(job).start()
    r.frames.alive = True
    _watched(r)
    r.run()
    assert r.recovery.levels == [] and job.runs == 1


def test_stuck_native_call_gets_a_new_worker(rig):
    """A step that never looks at its token: it is fenced off and the run goes on."""
    job = Script()
    r = rig(job).start()
    from foumacro.core.token import CancelToken

    class Alive:
        def is_alive(self):
            return True
    spawned = []
    r.engine._worker, r.engine._spawn_worker = Alive(), lambda: spawned.append(1)
    r.engine._token = CancelToken("old")
    r.engine._cancel("stall")
    r.clock.advance(5)
    r.engine.monitor_tick()
    assert not spawned
    r.clock.advance(20)
    r.engine.monitor_tick()
    assert spawned and r.engine._token is None


def test_real_recovery_closes_and_resets(rig):
    from foumacro.routines.game import Recovery
    r = rig(Script(body=_stuck), real_recovery=Recovery()).start()
    _watched(r)
    r.engine.health._row["job"] = 1     # the second in a row: character reset
    r.engine.health._last = r.clock.now()
    r.run()
    keys = [k for k, how in r.sent() if how == "down"]
    assert keys[-3:] == ["esc", "r", "enter"]
    assert r.left_down() == []
