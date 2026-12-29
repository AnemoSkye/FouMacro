"""Did a merchant just load? Roblox keeps an index of the assets it used, with times. A merchant's model being used is
a visit. This only ever opens the index read-only, and looks at nothing but the time next to three known asset names.

Roblox keeps a loaded model in memory, so each merchant shows here once per Roblox session. Chat covers the rest.
(MMacro gets around that by swapping entries in Roblox's cache. FouMacro does not change Roblox's files.)
"""
from __future__ import annotations

import glob
import os
import re
import sqlite3
import time
from pathlib import Path
from urllib.request import pathname2url

ADDRESS = re.compile(rb"/(?:v\d+/)?sc\d+/([0-9a-f]{32})")
KNOWN = {"e19e08c3454fe2d8fac8d447434a7c16": "Mari", "7a41a0002e8294562cd0ac3048386152": "Jester",
         "6a3e15a8e4d909486bc445bdb8fe4996": "Rin"}
EVERY_S = 3.0


def find_db() -> Path | None:
    base = os.environ.get("LOCALAPPDATA")
    if not base:
        return None
    found = [Path(base) / "Roblox" / "rbx-storage.db"]
    store = os.path.join(base, "Packages", "ROBLOXCORPORATION.ROBLOX*")
    for sub in (("LocalCache", "Local", "Roblox"), ("LocalState",)):
        found += map(Path, glob.glob(os.path.join(store, *sub, "rbx-storage.db")))
    found = [p for p in found if p.is_file()]
    return max(found, key=lambda p: p.stat().st_mtime) if found else None


class MerchantCache:
    def __init__(self, path: Path | None = None, since_ms: int | None = None):
        self.path = path
        self.since = int(time.time() * 1000) if since_ms is None else since_ms
        self._looked = 0.0

    def poll(self) -> list[str]:
        if time.monotonic() - self._looked < EVERY_S and self.path is None:
            return []
        self._looked = time.monotonic()
        path = self.path or find_db()
        if path is None:
            return []
        try:
            con = sqlite3.connect(f"file:{pathname2url(str(path))}?mode=ro", uri=True, timeout=1)
        except sqlite3.Error:
            return []
        try:
            rows = con.execute("SELECT content, atime FROM files WHERE +category = 11 AND atime > ?", (self.since,)).fetchall()
        except sqlite3.Error:
            return []
        finally:
            con.close()
        came, ahead = set(), time.time() * 1000 + 60_000
        for content, atime in rows:
            if atime > ahead:
                continue
            self.since = max(self.since, atime)
            m = ADDRESS.search(content or b"")
            if m and m.group(1).decode() in KNOWN:
                came.add(KNOWN[m.group(1).decode()])
        return sorted(came)
