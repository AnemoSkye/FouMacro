"""Adds up what really happened in a stretch of time. Only counts rows that were written when something was seen or done;
nothing here is guessed or filled in."""
from __future__ import annotations

import collections
from dataclasses import dataclass, field

OUTCOMES = ("used", "unproven", "refused", "missing")
ON, OFF = ("started", "resumed"), ("stopped", "killed", "paused")


@dataclass
class Report:
    start: float
    end: float
    running_s: float = 0.0
    runs: list = field(default_factory=list)            # [(from, to)] while the macro was working
    timeline: list = field(default_factory=list)        # [(from, to, biome)], only while it was working
    biomes: collections.Counter = field(default_factory=collections.Counter)       # how often each one started
    biome_s: collections.Counter = field(default_factory=collections.Counter)
    counts: collections.Counter = field(default_factory=collections.Counter)
    merchants: collections.Counter = field(default_factory=collections.Counter)
    items: dict = field(default_factory=dict)           # {tool: Counter of outcomes}
    item_times: list = field(default_factory=list)      # [(time, tool)] of the uses that worked
    causes: collections.Counter = field(default_factory=collections.Counter)       # why it got stuck
    auras: list = field(default_factory=list)           # [(odds, name)], best first
    lost: int = 0
    back: int = 0

    @property
    def empty(self) -> bool:
        return self.running_s < 1 and not (self.counts or self.biomes or self.items)

    @property
    def fish(self) -> int:
        return int(self.counts["Fish caught"])

    @property
    def fish_an_hour(self) -> float:
        """Only once there is enough to go by."""
        return self.fish * 3600 / self.running_s if self.running_s >= 300 else 0.0

    @property
    def uptime(self) -> float:
        """Share of the stretch in which the macro was working, 0 to 1."""
        return min(1.0, self.running_s / max(1.0, self.end - self.start))


def build(rows, start: float, end: float) -> Report:
    """`rows` are (time, kind, name, n), oldest first. Rows before `start` only say what was going on when it began."""
    r = Report(start, end)
    on, biome, since = False, "", start

    def close(t: float) -> None:
        """The stretch from `since` to `t` was one thing: working or not, in one biome."""
        nonlocal since
        a, b = max(since, start), min(t, end)
        if on and b > a:
            r.running_s += b - a
            if r.runs and r.runs[-1][1] >= a:
                r.runs[-1] = (r.runs[-1][0], b)
            else:
                r.runs.append((a, b))
            if biome:
                r.biome_s[biome] += b - a
                if r.timeline and r.timeline[-1][2] == biome and r.timeline[-1][1] >= a:
                    r.timeline[-1] = (r.timeline[-1][0], b, biome)
                else:
                    r.timeline.append((a, b, biome))
        since = t

    for t, kind, name, n in rows:
        if t > end:
            break
        inside = t >= start
        if kind == "run":
            close(t)
            on, biome = name in ON, "" if name == "started" else biome
        elif kind in ("biome", "here"):
            close(t)
            biome = name
            if inside and kind == "biome":
                r.biomes[name] += n
        elif not inside:
            continue
        elif kind == "count":
            r.counts[name] += n
        elif kind == "merchant":
            r.merchants[name] += n
        elif kind == "item":
            tool, _, outcome = name.rpartition(":")
            r.items.setdefault(tool, collections.Counter())[outcome] += n
            if outcome == "used":
                r.item_times.append((t, tool))
        elif kind == "stuck":
            r.causes[name] += n
        elif kind == "aura":
            r.auras.append((n, name))
        elif kind == "link":
            r.lost += name == "lost"
            r.back += name == "back"
    close(end)
    r.auras.sort(reverse=True)
    return r
