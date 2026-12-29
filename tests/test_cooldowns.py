"""One item, one press: whatever the thread, the restart or the rejoin."""
import json
import threading

import pytest

from foumacro.core.clock import Clock, FakeClock
from foumacro.core.cooldowns import CooldownManager, NotYet

SC, BR = "Strange Controller", "Biome Randomizer"


def make(tmp_path, clock=None):
    return CooldownManager(clock or FakeClock(), tmp_path / "cooldowns.json")


def use(m, key=SC, wait=1200):
    with m.attempt(key, wait) as a:
        a.pressing()
        a.used("proof")


def test_the_full_wait_starts_with_the_press_once_it_worked(tmp_path):
    m = make(tmp_path)
    with m.attempt(SC, 1200) as a:
        a.pressing()
        m.clock.advance(12)
        a.used("the biome changed")
    assert m.remaining(SC) == pytest.approx(1188)
    with pytest.raises(NotYet) as e:
        m.attempt(SC, 1200)
    assert e.value.wait_s == pytest.approx(1188)
    m.clock.advance(1188)
    assert m.ready(SC)


def test_it_survives_a_restart(tmp_path):
    m = make(tmp_path)
    use(m)
    m.clock.advance(100)
    again = make(tmp_path, m.clock)
    assert again.remaining(SC) == pytest.approx(1100) and again.record(SC).uses == 1


def test_a_crash_between_press_and_proof_does_not_lead_to_a_second_press(tmp_path):
    m = make(tmp_path)
    m.attempt(SC, 1200).pressing()                      # and nothing after it: the program died here
    again = make(tmp_path, m.clock)
    assert again.record(SC).outcome == "pressed" and again.remaining(SC) == pytest.approx(300)


def test_without_proof_the_wait_doubles_up_to_the_full_one(tmp_path):
    m, waits = make(tmp_path), []
    for _ in range(5):
        with m.attempt(SC, 1200) as a:
            a.pressing()
        waits.append(round(m.remaining(SC)))
        m.clock.advance(m.remaining(SC))
    assert waits == [300, 600, 1200, 1200, 1200]
    use(m)
    assert m.record(SC).misses == 0


def test_an_error_or_a_cancel_counts_as_unproven_and_frees_the_lock(tmp_path):
    m = make(tmp_path)
    with pytest.raises(ValueError):
        with m.attempt(SC, 1200) as a:
            a.pressing()
            raise ValueError("window closed")
    r = m.record(SC)
    assert (r.outcome, r.how) == ("unproven", "window closed") and m.remaining(SC) == 300 and not m.busy


def test_the_game_says_how_long_is_left(tmp_path):
    m = make(tmp_path)
    with m.attempt(BR, 2100) as a:
        a.pressing()
        a.refused("recharging", 1500)
    assert m.remaining(BR) == 1500
    m.clock.advance(1500)
    with m.attempt(BR, 2100) as a:
        a.refused("recharging", 3)                      # misread: still not sooner than the floor
    assert m.remaining(BR) == 300


def test_a_setting_below_the_floor_is_lifted_to_it(tmp_path):
    m = make(tmp_path)
    use(m, wait=5)
    assert m.remaining(SC) == 300


def test_two_different_items_keep_a_gap(tmp_path):
    m = make(tmp_path)
    use(m, SC)
    assert m.remaining(BR) == pytest.approx(m.gap_s)
    m.clock.advance(m.gap_s)
    assert m.ready(BR)


def test_threads_can_not_press_twice(tmp_path):
    m, gate, pressed, refused = make(tmp_path, Clock()), threading.Barrier(12), [], []

    def go(n):
        gate.wait()
        try:
            with m.attempt((SC, BR)[n % 2], 1200) as a:
                a.pressing()
                pressed.append(n)
                threading.Event().wait(0.02)
                a.used("yes")
        except NotYet:
            refused.append(n)
    threads = [threading.Thread(target=go, args=(n,)) for n in range(12)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert len(pressed) == 1 and len(refused) == 11


@pytest.mark.parametrize("text", ["", "{", "[1, 2]", '{"items": {"Strange Controller": {"ready_at": "soon"}}}', '{"items": 5}'])
def test_a_broken_file_never_breaks_the_start_or_leads_to_a_burst(tmp_path, text):
    (tmp_path / "cooldowns.json").write_text(text)
    m = make(tmp_path)
    assert m.remaining(SC) in (0, 300)
    m.clock.advance(300)
    use(m)
    assert json.loads((tmp_path / "cooldowns.json").read_text())["items"][SC]["outcome"] == "used"


def test_a_clock_that_was_set_back_does_not_block_for_days(tmp_path):
    m = make(tmp_path)
    m.clock.advance(400_000)
    use(m)
    early = FakeClock()
    assert make(tmp_path, early).remaining(SC) <= 300


def test_clearing_by_hand(tmp_path):
    m = make(tmp_path)
    use(m)
    m.clear()
    assert m.ready(SC) and m.ready(BR)
