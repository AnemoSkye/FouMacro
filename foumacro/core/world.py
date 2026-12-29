"""What the macro believes about the game right now. Reset whenever that belief could be wrong."""
from __future__ import annotations

import threading
from dataclasses import dataclass, field


@dataclass
class World:
    biome: str = ""
    biome_at: float = 0.0               # clock.now() when it started
    biome_wall: float = 0.0
    aura: str = ""
    in_menu: bool = False
    place: str = "unknown"              # unknown, spawn or fishing_spot
    joined_at: float = 0.0
    fish_points: float | None = None
    recent: list = field(default_factory=list)      # [(wall time, biome)], newest first
    lock: threading.RLock = field(default_factory=threading.RLock, repr=False)

    def moved(self, place: str = "unknown") -> None:
        self.place = place

    def fresh_join(self, now: float) -> None:
        self.place, self.joined_at, self.in_menu = "spawn", now, False

    def left_server(self) -> None:
        """Roblox was closed: what comes next has a biome of its own."""
        with self.lock:
            self.biome, self.aura = "", ""

    def set_biome(self, name: str, now: float, wall: float) -> bool:
        """True when it changed."""
        with self.lock:
            if not name or name == self.biome:
                return False
            self.biome, self.biome_at, self.biome_wall = name, now, wall
            self.recent.insert(0, (wall, name))
            del self.recent[200:]
            return True
