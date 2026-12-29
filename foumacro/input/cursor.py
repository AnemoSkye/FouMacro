"""Moves the mouse the way a hand does: off gently, quickest halfway, and settling on the spot."""
from __future__ import annotations

import math

STEP_S = 0.008                  # 125 moves a second, what an ordinary mouse sends
LONGEST_S = 0.34


def ease(t: float) -> float:
    """0 to 1 without a jerk at either end."""
    return t * t * t * (t * (6 * t - 15) + 10)


def glide_time(distance: float) -> float:
    """Seconds for a move of so many pixels. Far takes longer, but not in proportion."""
    return 0.0 if distance < 3 else min(LONGEST_S, 0.07 + 0.0095 * math.sqrt(distance))


def path(start: tuple[int, int], end: tuple[int, int], seconds: float, step_s: float = STEP_S) -> list[tuple[int, int]]:
    """Every spot on the way, the last one exactly `end`."""
    n = max(1, round(seconds / step_s))
    out = [(round(start[0] + (end[0] - start[0]) * ease(i / n)), round(start[1] + (end[1] - start[1]) * ease(i / n)))
           for i in range(1, n)]
    return [*out, end]


def glide(ctx, end: tuple[int, int], smooth: bool = True) -> None:
    """Take the mouse to `end`. Every step goes through the guard, so a stop halts it on the way."""
    guard, clock = ctx.guard, ctx.clock
    start = guard.backend.cursor()
    far = math.dist(start, end)
    if smooth and far >= 3:
        spots = path(start, end, glide_time(far))
        began = clock.now()
        for i, spot in enumerate(spots):
            guard.move(ctx.token, *spot)
            left = began + (i + 1) * STEP_S - clock.now()       # against one start time, so slow steps don't add up
            if left > 0:
                clock.sleep(left)
    else:                       # Roblox only takes a click on something it saw the mouse arrive at
        guard.move(ctx.token, end[0], end[1] + 5)
        clock.sleep(0.04)
        guard.move(ctx.token, *end)
