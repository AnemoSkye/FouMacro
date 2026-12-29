"""Counts of what happened, kept in stats.jsonl on this PC."""
from __future__ import annotations

import collections
import json
import math
import threading
import time
from pathlib import Path

from .report import Report, build

VIEWS = ("Last run", "Last hour", "Today", "Last 7 days", "Last 30 days", "All time")
MAX_BYTES = 20_000_000


class Stats:
    def __init__(self, bus, clock, home: Path | None, odds=lambda aura, biome: None):
        self.clock, self._odds = clock, odds
        self.path = Path(home) / "stats.jsonl" if home else None
        self._lock = threading.Lock()
        self._rows: list[tuple[float, str, str, float]] = []       # time, kind, name, n
        self._load()
        self._close_open_run()
        bus.on("count", lambda _, d: self.add("count", d["name"], d["n"]))
        bus.on("biome", lambda _, d: self.add("biome", d["name"], 1) if d.get("running") else None)
        bus.on("merchant", lambda _, d: self.add("merchant", d["name"], 1) if d.get("running") else None)
        bus.on("connection", lambda _, d: self.add("count", "Reconnects", 1) if d["what"] == "back" else None)
        bus.on("recovery", lambda _, d: self.add("count", "Watchdog recoveries", 1) if d["what"] == "started" else None)
        bus.on("connection", lambda _, d: self.add("link", d["what"], 1))
        bus.on("run", lambda _, d: self.add("run", d["what"], 1))
        bus.on("state", self._state)
        bus.on("here", lambda _, d: self.add("here", d["biome"], 1))
        bus.on("item", lambda _, d: self.add("item", f"{d['name']}:{d['outcome']}", 1))
        bus.on("incident", lambda _, d: self.add("stuck", d["item"].cause, 1))
        bus.on("aura", self._aura)

    def _state(self, _kind, d) -> None:
        """A stop you can continue from is not running time."""
        if d["new"] == "paused":
            self.add("run", "paused", 1)
        elif d["old"] == "paused" and d["new"] == "running":
            self.add("run", "resumed", 1)

    def _aura(self, _kind, d) -> None:
        n = self._odds(d["name"], d.get("biome", "")) if d.get("running") else None
        if n and n >= 1000:             # the common ones come by every few seconds
            self.add("aura", d["name"], n)

    def _close_open_run(self) -> None:
        """The program ended without saying so (a crash, the power): the run ended with the last thing it wrote."""
        last = next((q for q in reversed(self._rows) if q[1] == "run"), None)
        if last is not None and last[2] in ("started", "resumed"):
            self._write((self._rows[-1][0], "run", "stopped", 1.0))

    def _load(self) -> None:
        if self.path is None or not self.path.exists():
            return
        try:
            with open(self.path, encoding="utf-8") as f:
                for line in f:
                    try:
                        t, kind, name, n = json.loads(line)
                        self._rows.append((float(t), str(kind), str(name), float(n)))
                    except (ValueError, TypeError):
                        continue        # one bad line costs one line
        except OSError:
            pass

    def add(self, kind: str, name: str, n: float) -> None:
        if not n:
            return
        self._write((math.floor(self.clock.wall() * 10) / 10, kind, name, n))

    def _write(self, row) -> None:
        with self._lock:
            self._rows.append(row)
            if self.path is not None:
                try:
                    if not self.path.exists() or self.path.stat().st_size < MAX_BYTES:
                        with open(self.path, "a", encoding="utf-8") as f:
                            f.write(json.dumps(row, ensure_ascii=False) + "\n")
                except OSError:
                    pass

    def since(self, view: str) -> float:
        now = self.clock.wall()
        if view == "Last run":
            return next((t for t, k, name, _ in reversed(self._rows) if k == "run" and name == "started"), now)
        if view == "Today":
            d = time.localtime(now)
            return time.mktime((d.tm_year, d.tm_mon, d.tm_mday, 0, 0, 0, 0, 0, -1))
        return {"Last hour": now - 3600, "Last 7 days": now - 7 * 86400, "Last 30 days": now - 30 * 86400}.get(view, 0.0)

    def totals(self, view: str) -> dict[str, collections.Counter]:
        """{'count': Counter, 'biome': Counter, 'merchant': Counter} from the start of the view."""
        start = self.since(view)
        out = {k: collections.Counter() for k in ("count", "biome", "merchant")}
        with self._lock:
            for t, kind, name, n in self._rows:
                if t >= start and kind in out:
                    out[kind][name] += n
        return out

    def running_s(self, view: str) -> float:
        """Time spent running inside the view."""
        return self.report(self.since(view)).running_s

    def report(self, start: float, end: float | None = None) -> Report:
        """Everything between two moments."""
        with self._lock:
            rows = sorted(self._rows, key=lambda q: q[0])
        return build(rows, start, self.clock.wall() if end is None else end)

    def recent_biomes(self, seconds: float) -> list[tuple[float, str]]:
        start = self.clock.wall() - seconds
        with self._lock:
            rows = [(t, name) for t, k, name, _ in self._rows if k == "biome"]
        before = [r for r in rows if r[0] < start][-1:]
        return before + [r for r in rows if r[0] >= start]
