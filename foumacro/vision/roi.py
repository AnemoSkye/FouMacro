"""Screen regions as fractions of the Roblox window (0.0-1.0), measured at 1920x1080 and 100% display scale."""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

DATA = Path(__file__).resolve().parents[1] / "data"


@dataclass(frozen=True)
class Roi:
    x: float
    y: float
    w: float
    h: float

    def __post_init__(self):
        if not (0 <= self.x <= 1 and 0 <= self.y <= 1 and 0 < self.w <= 1 and 0 < self.h <= 1
                and self.x + self.w <= 1.001 and self.y + self.h <= 1.001):
            raise ValueError(f"Region outside the window: {self.x}, {self.y}, {self.w}, {self.h}")

    @classmethod
    def from_pixels(cls, box: tuple[float, float, float, float], size: tuple[int, int]) -> "Roi":
        """(left, top, right, bottom) in window pixels."""
        left, top, right, bottom = box
        w, h = size
        return cls(round(left / w, 5), round(top / h, 5), round((right - left) / w, 5), round((bottom - top) / h, 5))

    def pixels(self, size: tuple[int, int]) -> tuple[int, int, int, int]:
        w, h = size
        left, top = round(self.x * w), round(self.y * h)
        return left, top, max(left + 1, round((self.x + self.w) * w)), max(top + 1, round((self.y + self.h) * h))

    @property
    def centre(self) -> tuple[float, float]:
        return self.x + self.w / 2, self.y + self.h / 2

    def part(self, x: float, y: float, w: float, h: float) -> "Roi":
        """A region inside this one, in fractions of it."""
        return Roi(self.x + x * self.w, self.y + y * self.h, w * self.w, h * self.h)

    def grown(self, by: float) -> "Roi":
        """Bigger by `by` of the window on every side, kept inside it."""
        x, y = max(0.0, self.x - by), max(0.0, self.y - by)
        return Roi(x, y, min(1.0, self.x + self.w + by) - x, min(1.0, self.y + self.h + by) - y)

    def as_list(self) -> list[float]:
        return [self.x, self.y, self.w, self.h]


@dataclass(frozen=True)
class Point:
    key: str
    label: str
    group: str
    kind: str           # button (clicked) or area (only looked at)
    default: Roi


class Points:
    """The named regions: shipped defaults, with the user's own calibration on top."""

    def __init__(self, cfg):
        self.cfg = cfg
        raw = json.loads((DATA / "points.json").read_text(encoding="utf-8"))
        self.base: tuple[int, int] = tuple(raw["base"])
        self.known = {k: Point(k, p["label"], p["group"], p["kind"], Roi(*p["rect"])) for k, p in raw["points"].items()}

    def get(self, key: str) -> Roi:
        mine = self.cfg.get("calibration.rois").get(key)
        if isinstance(mine, list) and len(mine) == 4:
            try:
                return Roi(*map(float, mine))
            except (TypeError, ValueError):
                pass                    # a bad hand edit falls back to the default
        return self.known[key].default

    def is_custom(self, key: str) -> bool:
        return key in self.cfg.get("calibration.rois")

    def set(self, key: str, roi: Roi) -> None:
        if key not in self.known:
            raise KeyError(key)
        self.cfg.set("calibration.rois", {**self.cfg.get("calibration.rois"), key: roi.as_list()})

    def reset(self, key: str | None = None) -> None:
        kept = {} if key is None else {k: v for k, v in self.cfg.get("calibration.rois").items() if k != key}
        self.cfg.set("calibration.rois", kept)

    def groups(self) -> dict[str, list[Point]]:
        out: dict[str, list[Point]] = {}
        for p in self.known.values():
            out.setdefault(p.group, []).append(p)
        return out
