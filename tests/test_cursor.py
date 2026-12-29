"""The mouse glides: no jumps, no jitter, and it always ends exactly where it should."""
import math

import pytest

from foumacro.core.errors import Cancelled
from foumacro.core.token import CancelToken
from foumacro.input.cursor import LONGEST_S, glide, glide_time, path
from foumacro.routines.game import _third

from .fakes import Script


@pytest.mark.parametrize("a, b", [((0, 0), (1900, 1000)), ((900, 500), (905, 502)), ((1500, 80), (20, 1000)), ((5, 5), (5, 5))])
def test_the_way_is_even_and_ends_on_the_spot(a, b):
    spots = path(a, b, glide_time(math.dist(a, b)))
    assert spots[-1] == b
    steps = [math.dist(p, q) for p, q in zip([a, *spots], spots)]
    if len(steps) > 6:
        top = steps.index(max(steps))
        assert 0.25 < top / len(steps) < 0.75               # quickest halfway
        assert steps[0] < 0.2 * max(steps) and steps[-1] < 0.2 * max(steps)
        assert max(steps) < 0.12 * math.dist(a, b) + 2        # nothing you would see as a jump
    left = [math.dist(p, b) for p in spots]
    assert left == sorted(left, reverse=True)


def test_far_takes_longer_but_never_long():
    times = [glide_time(d) for d in (0, 10, 100, 1000, 3000)]
    assert times == sorted(times) and times[0] == 0 and times[-1] <= LONGEST_S


@pytest.mark.parametrize("smooth", [True, False])
def test_glide_lands_exactly(rig, smooth):
    r = rig(Script(body=lambda ctx: glide(ctx, (1234, 567), smooth))).start()
    began = r.clock.now()
    r.run()
    moves = r.sent("move")
    assert moves[-1] == (1234, 567) and (len(moves) > 15) is smooth
    assert r.clock.now() - began < 0.6


def test_a_stop_halts_it_on_the_way(rig):
    r = rig().start()
    token = CancelToken()

    class Ctx:
        guard, clock = r.guard, r.clock
    Ctx.token = token
    r.clock.on_sleep = lambda t: len(r.sent("move")) == 8 and token.cancel("stop")
    r.lease.window = r.windows.find()
    with pytest.raises(Cancelled), r.guard.transaction(token):
        glide(Ctx, (1800, 900))
    assert len(r.sent("move")) == 8


@pytest.mark.parametrize("n", [7, -10, 40, 1])
def test_turning_in_thirds_adds_up(n):
    assert sum(_third(n, i) for i in range(3)) == n
