"""Import a walk from an AutoHotkey script: its Send {key Down/Up} and Sleep lines, and nothing else. The script is
read as text and never run."""
from __future__ import annotations

import re

from ..input.keys import canon

_SEND = re.compile(r"^\s*Send(?:Input|Event|Play)?\s*[,(]?\s*(.+?)\s*\)?\s*$", re.I)
_KEY = re.compile(r"\{\s*([^{}\s]+)\s*(down|up)?\s*(\d+)?\s*\}", re.I)
_SLEEP = re.compile(r"^\s*(?:Sleep|walkSleep|HyperSleep)\s*[,(]?\s*(\d+)\s*\)?\s*$", re.I)
_SELL = re.compile(r"^\s*;+\s*=*\s*sell\s*=*\s*$", re.I)
WALK = {"w", "a", "s", "d", "space", "shift", "e", "f", "q"}
LIMIT_S = 300.0


class BadScript(ValueError):
    pass


def parse(text: str) -> dict:
    """{'events': [(t, 'down'|'up', key)], 'returns': [...]}: the walk, and the part after a '; SELL' line."""
    parts, t = [[]], 0.0
    for raw in text.splitlines():
        if _SELL.match(raw):
            if len(parts) == 2:
                raise BadScript("The script has more than one ; SELL line")
            parts.append([])
            t = 0.0
            continue
        line = re.split(r"\s;", raw, maxsplit=1)[0]
        if line.lstrip().startswith(";"):
            continue
        m = _SLEEP.match(line)
        if m:
            t += int(m.group(1)) / 1000
            continue
        m = _SEND.match(line)
        if not m:
            continue
        for name, how, _ in _KEY.findall(m.group(1)):
            try:
                key = canon(name)
            except ValueError:
                continue
            if key not in WALK:
                continue
            if how:
                parts[-1].append((round(t, 4), how.lower(), key))
            else:
                parts[-1] += [(round(t, 4), "down", key), (round(t + 0.05, 4), "up", key)]
        if t > LIMIT_S:
            raise BadScript("The walk is longer than 5 minutes")
    walks = [_close(p) for p in parts]
    if not walks[0]:
        raise BadScript("No walk found. The script needs lines like: Send {w Down}, Sleep 1200, Send {w Up}")
    return {"events": walks[0], **({"returns": walks[1]} if len(walks) > 1 and walks[1] else {})}


def _close(events: list) -> list:
    """Start at the first key, in time order, with every key let go at the end."""
    if not events:
        return []
    events = sorted(events, key=lambda e: e[0])
    start, end, down = events[0][0], events[-1][0], set()
    out = []
    for t, how, key in events:
        if (how == "down") == (key in down):        # pressed twice or lifted twice
            continue
        down ^= {key}
        out.append([round(t - start, 4), how, key])
    return out + [[round(end - start + 0.05, 4), "up", key] for key in sorted(down)]
