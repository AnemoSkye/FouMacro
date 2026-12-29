"""Template matching against the PNGs in calibration_samples (yours win over the shipped ones)."""
from __future__ import annotations

import threading
import time
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np

from .capture import crop
from .roi import DATA, Roi

BASE_HEIGHT = 1080


@dataclass(frozen=True)
class Sample:
    name: str
    file: str
    label: str
    point: str | None       # where to look; None for the whole window
    used_for: str
    essential: bool = False


SAMPLES = [
    Sample("start", "start_button.png", "Start / Play button", "title.start", "starting the game after a rejoin", True),
    Sample("disconnect", "disconnect_modal.png", "Disconnected message", "modal.disconnect", "starting the game after a rejoin", True),
    Sample("hud", "hud.png", "Side buttons (in-game HUD)", "hud.area", "knowing you are in the game", True),
    Sample("roll_off", "auto_roll_off.png", "Auto Roll button while off", "roll.auto", "Keep rolling"),
    Sample("roll_on", "auto_roll_on.png", "Auto Roll button while on", "roll.auto", "Keep rolling"),
    Sample("craft_menu", "crafting_menu.png", "Crafting menu", "craft.bar", "Crafting"),
    Sample("craft_slot", "crafting_slot.png", "Recipe slot", "craft.slot", "Crafting"),
    Sample("craft_add", "crafting_add_button.png", "Add Everything button", "craft.add_all", "Crafting"),
    Sample("craft_close", "crafting_close.png", "Crafting close X", "craft.close", "Crafting"),
    Sample("merchant_prompt", "merchant_prompt.png", "Talk prompt (E)", "merchant.prompt", "Merchants"),
    Sample("merchant_dialog", "merchant_dialog.png", "Merchant dialogue choices", "dialogue.choices", "Merchants"),
    Sample("merchant_slot", "merchant_slot.png", "Merchant item slot", "merchant.slot1", "Merchants"),
    Sample("merchant_buy", "merchant_buy_button.png", "Purchase button", "merchant.buy", "Merchants"),
    Sample("fishing_cast", "fishing_cast.png", "Fish button (ready to cast)", "fishing.button", "Fishing"),
    Sample("fishing_wait", "fishing_bobber.png", "Line out (bobber)", "fishing.button", "Fishing"),
    Sample("fishing_bite", "fishing_bite.png", "Bite icon lit", "fishing.icon", "Fishing"),
    Sample("eden", "eden.png", "Eden", None, "Look for Eden"),
]
BY_NAME = {s.name: s for s in SAMPLES}


@dataclass(frozen=True)
class Match:
    score: float
    x: float                # middle, as a fraction of the window
    y: float


class Matcher:
    """Samples are saved at the size they had in a 1080-high window and scaled to whatever is on screen now."""

    def __init__(self, folders: list[Path], points, cfg):
        self.folders, self.points, self.cfg = [Path(f) for f in folders], points, cfg
        self._cache: dict[str, tuple[float, np.ndarray]] = {}
        self._scaled: dict[tuple, np.ndarray] = {}
        self._lock = threading.Lock()
        self._paths: dict[str, tuple[float, Path | None]] = {}

    # ---------------------------------------------------------------- files
    def path(self, file: str) -> Path | None:
        """Asked for many times a second while fishing, so the disk is only looked at once a second."""
        now = time.monotonic()
        at, found = self._paths.get(file, (-1e9, None))
        if now - at > 1.0:
            found = next((f / file for f in [*self.folders, DATA / "templates"] if (f / file).is_file()), None)
            self._paths[file] = (now, found)
        return found

    def has(self, name: str) -> bool:
        return self.path(self._file(name)) is not None

    def _file(self, name: str) -> str:
        return BY_NAME[name].file if name in BY_NAME else name

    def load(self, name: str) -> np.ndarray | None:
        path = self.path(self._file(name))
        if path is None:
            return None
        stamp = path.stat().st_mtime
        with self._lock:
            hit = self._cache.get(str(path))
            if hit and hit[0] == stamp:
                return hit[1]
        img = cv2.imdecode(np.fromfile(path, np.uint8), cv2.IMREAD_GRAYSCALE)    # imread fails on non-English paths
        if img is None:
            return None
        with self._lock:
            self._cache[str(path)] = (stamp, img)
            self._scaled = {k: v for k, v in self._scaled.items() if k[0] != str(path)}
        return img

    def save(self, name: str, rgb: np.ndarray, window_height: int) -> Path:
        """Keep a crop from a live window as this sample, brought to 1080 scale."""
        k = BASE_HEIGHT / window_height
        if abs(k - 1) > 0.01:
            rgb = cv2.resize(rgb, None, fx=k, fy=k, interpolation=cv2.INTER_AREA if k < 1 else cv2.INTER_CUBIC)
        folder = self.folders[0]
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / self._file(name)
        ok, data = cv2.imencode(".png", cv2.cvtColor(np.ascontiguousarray(rgb), cv2.COLOR_RGB2BGR))
        if not ok:
            raise ValueError("picture could not be encoded")
        data.tofile(path)
        self._paths.pop(self._file(name), None)
        return path

    # ---------------------------------------------------------------- matching
    def match(self, name: str, frame: np.ndarray, roi: Roi | None = None, scales=(1.0,)) -> Match | None:
        """Best spot of a sample in a full window frame, or None if there is no such sample."""
        tpl = self.load(name)
        if tpl is None:
            return None
        if roi is None:
            sample = BY_NAME.get(name)
            roi = self.points.get(sample.point).grown(0.02) if sample and sample.point else Roi(0, 0, 1, 1)
        h, w = frame.shape[:2]
        left, top, _, _ = roi.pixels((w, h))
        grey = cv2.cvtColor(np.ascontiguousarray(crop(frame, roi)), cv2.COLOR_RGB2GRAY)
        best = Match(0.0, 0.0, 0.0)
        for s in scales:
            t = self._at(str(self.path(self._file(name))), tpl, h / BASE_HEIGHT * s)
            if t.shape[0] > grey.shape[0] or t.shape[1] > grey.shape[1]:
                continue
            _, score, _, (x, y) = cv2.minMaxLoc(cv2.matchTemplate(grey, t, cv2.TM_CCOEFF_NORMED))
            if np.isfinite(score) and score > best.score:
                best = Match(float(score), (left + x + t.shape[1] / 2) / w, (top + y + t.shape[0] / 2) / h)
        return best

    def seen(self, name: str, frame: np.ndarray, threshold: float | None = None, scales=(1.0,)) -> Match | None:
        m = self.match(name, frame, scales=scales)
        return m if m and m.score >= (threshold or float(self.cfg.get("vision.threshold"))) else None

    def _at(self, path: str, tpl: np.ndarray, k: float) -> np.ndarray:
        if abs(k - 1) < 0.005:
            return tpl
        key = (path, round(k, 3))
        with self._lock:
            hit = self._scaled.get(key)
        if hit is None:
            size = max(4, round(tpl.shape[1] * k)), max(4, round(tpl.shape[0] * k))
            hit = cv2.resize(tpl, size, interpolation=cv2.INTER_AREA if k < 1 else cv2.INTER_LINEAR)
            with self._lock:
                self._scaled[key] = hit
        return hit

    def biomes(self) -> list[str]:
        """Biomes there is a banner sample for: calibration_samples/biome_sand_storm.png -> SAND STORM."""
        names = set()
        for folder in self.folders:
            if folder.is_dir():
                names |= {p.stem[6:].replace("_", " ").upper() for p in folder.glob("biome_*.png")}
        return sorted(names)
