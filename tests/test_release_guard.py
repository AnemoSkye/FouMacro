import threading

import pytest

from foumacro.core.errors import Cancelled, FocusLost
from foumacro.core.token import CancelToken
from foumacro.routines.game import ROUTES, Game

from .fakes import Script


def hold_everything(ctx):
    ctx.guard.down(ctx.token, "w")
    ctx.guard.down(ctx.token, "shift")
    ctx.guard.button_down(ctx.token, "left")


@pytest.mark.parametrize("ending", ["return", "error", "stop", "pause", "kill", "focus"])
def test_nothing_stays_held_however_a_step_ends(rig, ending):
    def body(ctx):
        hold_everything(ctx)
        assert set(ctx.guard.held) == {"w", "shift", "left"}
        if ending == "error":
            raise RuntimeError("bug")
        if ending == "focus":
            r.windows.front = 1
            ctx.guard.down(ctx.token, "a")
        if ending != "return":
            getattr(r.engine, ending, lambda: None)()
            ctx.sleep(1)
    r = rig(Script(body=body)).start()
    r.run()
    assert r.guard.held == [] and r.left_down() == []


def test_a_walk_cut_short_lets_go(rig):
    r = rig(Script(body=lambda ctx: Game(ctx).walk(ROUTES["cauldron"]))).start()
    began = r.clock.now()
    r.clock.on_sleep = lambda t: r.engine.stop() if t - began > 1.5 else None
    r.run()
    assert "w" in [k for k, _ in r.sent()] or "s" in [k for k, _ in r.sent()]
    assert r.left_down() == []


def test_a_whole_walk_ends_with_all_keys_up(rig):
    for name in ROUTES:
        held = set()
        for _, how, key in ROUTES[name]:
            (held.add if how == "down" else held.discard)(key)
        assert not held, name


def test_release_happens_even_if_the_press_blew_up(rig):
    r = rig()
    token = CancelToken()
    r.lease.window = r.windows.window
    real = r.backend.key

    def flaky(name, down):
        real(name, down)
        if down:
            raise OSError("sent, then failed")
    r.backend.key = flaky
    with pytest.raises(OSError):
        with r.guard.transaction(token):
            r.guard.down(token, "w")
    assert r.left_down() == [] and r.guard.held == []


def test_no_press_after_kill_or_cancel(rig):
    r = rig()
    r.lease.window = r.windows.window
    token = CancelToken()
    with pytest.raises(Cancelled):
        with r.guard.transaction(token):
            r.guard.kill()
            r.guard.down(token, "w")
    r.guard.unlock()
    with pytest.raises(Cancelled):
        with r.guard.transaction(token):
            token.cancel("stall")
            r.guard.down(token, "w")
    assert ("w", "down") not in r.sent()


def test_a_replaced_step_that_wakes_up_late_is_refused(rig):
    r = rig()
    r.lease.window = r.windows.window
    old, new = CancelToken("old"), CancelToken("new")
    with r.guard.transaction(new):
        with pytest.raises(Cancelled):
            r.guard.down(old, "w")
        r.guard.down(new, "s")
    assert r.sent()[0] == ("s", "down") and r.left_down() == []


def test_input_is_refused_unless_roblox_is_in_front(rig):
    r = rig()
    r.lease.window = r.windows.window
    token = CancelToken()
    with r.guard.transaction(token):
        r.windows.front = 1
        for press in (lambda: r.guard.down(token, "w"), lambda: r.guard.move(token, 1, 1),
                      lambda: r.guard.button_down(token), lambda: r.guard.type_char(token, "x")):
            with pytest.raises(FocusLost):
                press()
    assert r.backend.sent == []


def test_polite_lease_waits_for_you_and_isolated_does_not(rig):
    job = Script()
    r = rig(job).start()
    r.windows.front, r.windows.idle = 1, 0.0
    r.run()
    assert job.runs == 0 and r.windows.front == 1
    assert "Waiting for you" in r.engine.phase
    r.cfg.set("input.session", "isolated")
    r.clock.advance(5)
    r.run()
    assert job.runs == 1 and r.windows.front == 77


def test_kill_races_with_a_pressing_thread(rig):
    """A thread pressing as fast as it can never gets a key down after the kill's release."""
    r = rig()
    r.lease.window = r.windows.window
    for _ in range(30):
        r.guard.unlock()
        token, go = CancelToken(), threading.Event()

        def press():
            try:
                with r.guard.transaction(token):
                    go.set()
                    while True:
                        r.guard.down(token, "w")
            except Cancelled:
                pass
        t = threading.Thread(target=press)
        t.start()
        go.wait(2)
        r.guard.kill()
        t.join(2)
        assert not t.is_alive()
        assert r.left_down() == [] and r.guard.held == []
        r.backend.sent.clear()


def test_chord_never_lands_on_held_keys(rig):
    r = rig()
    r.lease.window = r.windows.window
    token = CancelToken()
    with r.guard.transaction(token):
        r.guard.down(token, "w")
        assert not r.guard.chord(["win", "alt", "g"])
    assert r.guard.chord(["win", "alt", "g"])
    assert r.left_down() == []
