"""What the macro believes about the game right now. Reset whenever that belief could be wrong."""
from __future__ import annotations

import threading
from dataclasses import dataclass, field


@dataclass
class World:
    biome: str = ""
    biome_at: float = 0.0               # clock.now() when it started
    biome_wall: float = 0.0
    game_time: str = ""                 # e.g. Daytime / Nighttime
    game_clock: str = ""                # e.g. "07:04" from HUD OCR
    game_solar_deg: float | None = None
    game_solar_pm: bool | None = None
    game_time_at: float = 0.0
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
            self.biome, self.aura, self.game_time = "", "", ""
            self.game_clock, self.game_solar_deg, self.game_solar_pm = "", None, None

    def set_biome(self, name: str, now: float, wall: float) -> bool:
        """True when it changed."""
        with self.lock:
            if not name or name == self.biome:
                return False
            self.biome, self.biome_at, self.biome_wall = name, now, wall
            self.recent.insert(0, (wall, name))
            del self.recent[200:]
            return True

    def set_time(
        self,
        name: str,
        now: float,
        clock: str = "",
        solar_deg: float | None = None,
        is_pm: bool | None = None,
    ) -> bool:
        """True when Sol's RNG time-of-day or clock changed."""
        with self.lock:
            changed = False
            if name and name != self.game_time:
                self.game_time = name
                changed = True
            if clock and clock != self.game_clock:
                self.game_clock = clock
                changed = True
            if solar_deg is not None and solar_deg != self.game_solar_deg:
                self.game_solar_deg = solar_deg
                changed = True
            if is_pm is not None and is_pm != self.game_solar_pm:
                self.game_solar_pm = is_pm
                changed = True
            if changed:
                self.game_time_at = now
            return changed
