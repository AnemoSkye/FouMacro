"""When an item may be used again. One place decides it, and it is kept on disk.

Rules nothing else in FouMacro can get around:
  * one attempt at a time, whichever thread asks
  * the press is written down before it is made, so a crash, a stop or a rejoin right after it can't lead to a second one
  * the full wait begins only once the game showed that the item worked. Without proof there is a short wait that doubles
"""
from __future__ import annotations

import json
import logging
import os
import threading
from dataclasses import asdict, dataclass
from pathlib import Path

log = logging.getLogger("foumacro.cooldowns")
FLOOR_S = 300.0             # never two presses of the same item closer together than this
GAP_S = 45.0                # nor of two different ones: the first may still be changing the biome


class NotYet(Exception):
    """The item is still waiting, or another attempt is going on."""

    def __init__(self, key: str, wait_s: float, why: str):
        super().__init__(f"{key}: {why}, {wait_s:.0f} s to go")
        self.key, self.wait_s, self.why = key, wait_s, why


@dataclass
class Record:
    """Times are wall-clock seconds, so they still mean the same after a restart."""

    ready_at: float = 0.0
    pressed_at: float = 0.0
    used_at: float = 0.0
    outcome: str = ""           # used, unproven, refused, missing or pressed (nobody came back to say)
    how: str = ""
    misses: int = 0             # tries in a row without proof
    same: int = 0               # uses in a row after which the biome stayed what it was
    uses: int = 0


class Attempt:
    """One go at using an item. Leave it without a verdict and it counts as unproven."""

    def __init__(self, manager: "CooldownManager", key: str, cooldown_s: float):
        self.manager, self.key, self.cooldown_s = manager, key, cooldown_s
        self.pressed = self.settled = False

    def pressing(self) -> None:
        """Call this right before Use is pressed."""
        self.pressed = True
        self.manager._note_press(self)

    def used(self, how: str, same: bool = False) -> None:
        """`same`: it was pressed, and the biome stayed what it was."""
        self.manager._settle(self, "used", how, same=same)

    def refused(self, how: str, wait_s: float | None = None) -> None:
        """The game said no. `wait_s` is what it said is left, if it did."""
        self.manager._settle(self, "refused", how, wait_s)

    def missing(self) -> None:
        """Not found. One look can be wrong, so it looks again in 10 minutes, then less and less often."""
        self.manager._settle(self, "missing", "none in the inventory")

    def unproven(self, how: str) -> None:
        self.manager._settle(self, "unproven", how)

    def __enter__(self) -> "Attempt":
        return self

    def __exit__(self, kind, error, _tb) -> bool:
        try:
            if not self.settled:
                self.unproven(str(error) or kind.__name__ if kind else "no proof that it worked")
        finally:
            self.manager._busy.release()
        return False


class CooldownManager:
    def __init__(self, clock, path: Path | None = None, gap_s: float = GAP_S, floor_s: float = FLOOR_S):
        self.clock, self.path, self.gap_s, self.floor_s = clock, Path(path) if path else None, gap_s, floor_s
        self._lock = threading.RLock()
        self._busy = threading.Lock()           # held for the whole of an attempt
        self._rows: dict[str, Record] = {}
        self._unknown_until = 0.0               # the file was unreadable: anything may have been used just now
        self._load()

    # ---------------------------------------------------------------- asking
    def record(self, key: str) -> Record:
        with self._lock:
            return self._rows.get(key) or Record()

    def remaining(self, key: str) -> float:
        """Seconds until `key` may be used. 0 when it is ready."""
        with self._lock:
            now = self.clock.wall()
            own = max(0.0, self.record(key).ready_at - now)
            last = max((r.pressed_at for k, r in self._rows.items() if k != key and r.pressed_at <= now), default=0.0)
            return max(own, last + self.gap_s - now, self._unknown_until - now, 0.0)

    def ready(self, key: str) -> bool:
        return self.remaining(key) <= 0 and not self._busy.locked()

    @property
    def busy(self) -> bool:
        return self._busy.locked()

    # ---------------------------------------------------------------- using
    def attempt(self, key: str, cooldown_s: float) -> Attempt:
        """`with cooldowns.attempt(...) as a:`. Raises NotYet instead of waiting, so nobody can pile up behind it."""
        if not self._busy.acquire(blocking=False):
            raise NotYet(key, 0.0, "another item is being used")
        left = self.remaining(key)
        if left > 0:
            self._busy.release()
            raise NotYet(key, left, "it is still waiting")
        return Attempt(self, key, max(float(cooldown_s), self.floor_s))

    def _note_press(self, a: Attempt) -> None:
        with self._lock:
            r, now = self._rows.setdefault(a.key, Record()), self.clock.wall()
            r.pressed_at, r.ready_at, r.outcome, r.how = now, now + self.floor_s, "pressed", ""
            self._save()

    def _settle(self, a: Attempt, outcome: str, how: str, wait_s: float | None = None, same: bool = False) -> None:
        with self._lock:
            if a.settled:
                return
            a.settled = True
            r, now = self._rows.setdefault(a.key, Record()), self.clock.wall()
            r.outcome, r.how = outcome, how[:120]
            if outcome == "used":
                r.used_at, r.misses, r.uses = r.pressed_at or now, 0, r.uses + 1
                r.same = r.same + 1 if same else 0
                r.ready_at = r.used_at + a.cooldown_s
            else:
                r.misses += 1
                first = self.floor_s * (2 if outcome == "missing" else 1)
                wait = min(first * 2 ** (r.misses - 1), a.cooldown_s) if wait_s is None else wait_s
                r.ready_at = now + max(wait, self.floor_s)
            self._save()
        log.info("%s: %s (%s). Next try in %d min", a.key, outcome, how, round((r.ready_at - now) / 60))

    # ---------------------------------------------------------------- by hand
    def clear(self, key: str | None = None) -> None:
        """Forget the waits. Only ever done by the person, on the Tasks page."""
        with self._lock:
            self._unknown_until = 0.0
            for k in [key] if key else list(self._rows):
                if k in self._rows:
                    self._rows[k].ready_at, self._rows[k].misses = 0.0, 0
                    if key is None:
                        self._rows[k].pressed_at = 0.0
            self._save()

    # ---------------------------------------------------------------- disk
    def _load(self) -> None:
        if self.path is None:
            return
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return
        except (OSError, ValueError) as e:
            log.warning("cooldowns.json could not be read (%s). Every item waits %d min to be safe", type(e).__name__, self.floor_s / 60)
            self._unknown_until = self.clock.wall() + self.floor_s
            return
        now = self.clock.wall()
        rows = data.get("items") if isinstance(data, dict) else None
        for key, row in rows.items() if isinstance(rows, dict) else ():
            if not isinstance(row, dict):
                continue
            r = Record(**{k: type(getattr(Record(), k))(v) for k, v in row.items()
                          if k in Record.__dataclass_fields__ and isinstance(v, (int, float, str))
                          and isinstance(v, str) == isinstance(getattr(Record(), k), str)})
            if r.pressed_at > now:              # the PC's clock was set back: don't wait for a day that is long gone
                r.ready_at, r.pressed_at = min(r.ready_at, now + self.floor_s), now
            self._rows[str(key)] = r

    def _save(self) -> None:
        if self.path is None:
            return
        try:
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps({"version": 1, "items": {k: asdict(r) for k, r in self._rows.items()}}, indent=1), encoding="utf-8")
            os.replace(tmp, self.path)
        except OSError as e:                    # still held in memory, so this run stays right
            log.warning("Cooldowns could not be saved: %s", e)
