"""The self-scan: the right cause, the smallest fix, longer waits, and an end to it when nothing helps."""
import logging

import pytest

from foumacro.core.clock import FakeClock
from foumacro.core.config import Config
from foumacro.core.errors import StepFailed
from foumacro.core.health import FIXES, LADDERS, Health, Look, diagnose
from foumacro.core.state import State

from .fakes import Script
from .test_watchdog import _stuck, _watched


@pytest.mark.parametrize("look, cause", [
    (Look(window="none", trouble="Roblox closed", keys=("w",)), "closed"),
    (Look(trouble="Disconnected (277)", menu="The Inventory"), "disconnected"),
    (Look(window="hung"), "not responding"),
    (Look(screen="title"), "title"),
    (Look(window="minimised"), "background"),
    (Look(front=False), "background"),
    (Look(screen="loading"), "loading"),
    (Look(keys=("w", "shift")), "stuck keys"),
    (Look(menu="The Inventory"), "menu open"),
    (Look(quiet_s=35), "standing still"),
])
def test_the_cause_is_named(look, cause):
    found = diagnose(look)
    assert found.cause == cause and found.words
    assert all(f in FIXES for f in LADDERS[cause])


def health(tmp_path, **cfg):
    c = Config(tmp_path)
    for k, v in cfg.items():
        c.set(f"watchdog.{k}", v)
    return Health(FakeClock(), c)


def test_fixes_get_stronger_and_waits_longer_until_the_job_works_again(tmp_path):
    h = health(tmp_path)
    got = [h.choose(Look(menu="The Inventory"), "fishing", "Fishing") for _ in range(4)]
    assert [i.fix for i, _ in got] == ["popups", "reset", "settings", "rejoin"]
    waits = [w for _, w in got[:3]]
    assert waits == sorted(waits) and waits[0] == 0 < waits[1] < waits[2]
    assert [i.outcome for i, _ in got] == ["came back"] * 3 + [""]
    h.worked("afk")                                     # another job doing well says nothing about this one
    assert h.incidents[-1].outcome == ""
    h.worked("fishing")
    assert h.incidents[-1].outcome == "worked"
    assert h.choose(Look(), "fishing", "Fishing")[0].fix == "popups"


def test_ten_quiet_minutes_start_the_ladder_again(tmp_path):
    h = health(tmp_path)
    h.choose(Look(), "a", "A")
    h.clock.advance(601)
    assert h.choose(Look(), "a", "A")[0].tries == 1


def test_the_breaker_trips_rests_longer_each_time_and_then_asks_for_a_person(tmp_path):
    h, rests = health(tmp_path, breaker_fixes=3, breaker_rest_min=10), []
    for _ in range(3):
        fixes = [h.choose(Look(), "a", "A")[0].fix for _ in range(4)]
        assert fixes[-1] == "pause" and "pause" not in fixes[:-1]
        assert not h.may_try_again()
        rests.append(h.open_until - h.clock.now())
        h.clock.advance(rests[-1])
        assert h.may_try_again() is (len(rests) < 3)
    assert rests == [600, 1200, 2400]
    h.fresh()
    assert h.trips == 0


def test_what_went_wrong_is_logged_with_its_cause_and_fix(rig, caplog):
    caplog.set_level(logging.INFO, "foumacro")
    r = rig(Script("fishing", body=_stuck)).start()
    r.recovery.menu = lambda engine: "Flarg's shop"
    _watched(r)
    r.run()
    it = r.engine.health.incidents[-1]
    assert (it.cause, it.fix, it.tries) == ("menu open", "popups", 1)
    assert "Cause: Flarg's shop was still open. Fix: closed what was open" in caplog.text
    assert r.kinds("incident")[0]["item"] is it


def test_a_key_windows_still_sees_as_down_is_let_go(rig):
    r = rig(Script(body=_stuck)).start()
    down = ["shift", "left mouse"]
    r.backend.held = lambda: list(down)
    _watched(r)
    r.run()
    assert r.engine.health.incidents[-1].keys == ("shift", "left mouse")
    assert ("shift", "up") in r.sent() and ("left", "up") in r.sent("mouse") and r.left_down() == []


def test_roblox_at_the_title_screen_is_started_instead_of_reset(rig):
    r = rig(Script(body=_stuck)).start()
    _watched(r)
    look = r.engine.look
    r.engine.look = lambda task: Look(**{**look(task).__dict__, "screen": "title"})
    r.run()
    assert r.recovery.levels == [] and r.engine._reconnect_why == "On the title screen"


def test_the_breaker_pauses_the_run_and_has_one_more_go_later(rig):
    r = rig(Script(body=_stuck, every=0)).start()
    r.cfg.set("watchdog.breaker_fixes", 2)
    _watched(r)
    end = r.clock.now() + 900
    while r.engine.state is not State.PAUSED:
        assert r.clock.now() < end
        r.engine.step()
    assert "kept getting stuck" in r.engine.machine.why and r.left_down() == []
    assert [d for d in r.kinds("recovery") if d["what"] == "broken"]
    r.clock.advance(300)
    r.engine.monitor_tick()
    assert r.engine.state is State.PAUSED
    r.clock.advance(400)
    r.engine.monitor_tick()
    assert r.engine.state is State.RUNNING


def test_your_own_stop_is_never_ended_by_the_breaker(rig):
    r = rig(Script()).start()
    r.engine.health.trips, r.engine.health.open_until = 1, r.clock.now()
    r.engine.pause()
    r.clock.advance(5000)
    r.engine.monitor_tick()
    assert r.engine.state is State.PAUSED


def test_a_failing_fix_does_not_end_the_run(rig):
    r = rig(Script(body=_stuck)).start()

    def bad(ctx, level):
        raise StepFailed("no window")
    r.recovery.run = bad
    _watched(r)
    r.run()
    assert r.engine.state is State.RUNNING and r.left_down() == []
