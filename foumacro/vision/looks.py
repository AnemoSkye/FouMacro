"""Reading the game by colour, where a look is quicker and surer than a template.

The colours and thresholds were tuned on the live game. Where they come from is in NOTICE.
All functions take RGB arrays and hold no state, so they can be tested on drawn pictures.
"""
from __future__ import annotations

import numpy as np

PLAY_GREEN = (0x7E, 0xFF, 0x91)


def _split(rgb):
    a = rgb.astype(np.int32)
    return a[..., 0], a[..., 1], a[..., 2]


def share(rgb: np.ndarray, colour: str) -> float:
    """Part of the picture (0-1) that is blue, red, dark, white or bright text. White allows for a tint over the whole
    screen (a night light, a colour filter, a biome): with one, the pure white of a menu arrives as light blue."""
    if rgb.size == 0:
        return 0.0
    r, g, b = _split(rgb)
    hi, lo = np.maximum(np.maximum(r, g), b), np.minimum(np.minimum(r, g), b)
    hit = {"blue": lambda: (b >= 140) & (b > r + 30) & (b > g + 30),
           "red": lambda: (r >= 140) & (r > g + 50) & (r > b + 20),
           "green": lambda: (g >= 140) & (g > r + 50) & (g > b + 50),
           "text": lambda: (lo >= 185) | ((hi >= 180) & (hi - lo >= 90)),
           "dark": lambda: hi <= 120,
           "white": lambda: (lo >= 160) & (hi - lo <= 80)}[colour]()
    return float(hit.mean())


def play_button(rgb: np.ndarray) -> bool:
    """The title screen's green Play lettering fills part of the button's box."""
    if rgb.size == 0:
        return False
    r, g, b = _split(rgb)
    k = g / 255.0
    hit = (g >= 150) & (np.abs(r - PLAY_GREEN[0] * k) <= 30) & (np.abs(b - PLAY_GREEN[2] * k) <= 30)
    return 0.02 <= float(hit.mean()) <= 0.95


PLAY_WORD = (0.0, 0.9, 0.19, 0.088)       # where it is, as x, y, width and height of the whole picture


def play_word(part: np.ndarray, w: int, h: int) -> tuple[float, float] | None:
    """The middle of the blue Play lettering in the title screen's bottom left corner, as fractions of the whole w x h
    picture. `part` is the PLAY_WORD part of it.
    Some versions of the title screen have it in blue instead of green. Measures and colour from PSniper by Prae (MIT)."""
    if part.size == 0:
        return None
    r, g, b = _split(part)
    # Its blue is (95, 125, 255). A night light or colour filter takes up to a third off red and green
    hit = (b >= 205) & (r >= 52) & (r <= 112) & (g >= 82) & (g <= 145) & (g > r + 12) & (b > g + 85)
    best = None
    for left, right in _runs(hit.any(axis=0), max(1, int(w * 0.015))):
        ys, _ = np.nonzero(hit[:, left:right + 1])
        if 0.035 * w < right - left < 0.065 * w and ys.max() - ys.min() > 0.02 * h and ys.size > 0.0002 * w * h:
            if best is None or ys.size > best[0]:
                best = (ys.size, (left + right) / 2 / w, PLAY_WORD[1] + (ys.min() + ys.max()) / 2 / h)
    return best and (float(best[1]), float(best[2]))


def _runs(where: np.ndarray, gap: int) -> list[tuple[int, int]]:
    """First and last index of each stretch, where holes of up to `gap` don't split one."""
    idx = np.flatnonzero(where)
    if not idx.size:
        return []
    cuts = np.flatnonzero(np.diff(idx) > gap)
    return list(zip(idx[np.r_[0, cuts + 1]], idx[np.r_[cuts, idx.size - 1]]))


def _patches(mask: np.ndarray, row_gap: int, col_gap: int) -> list[tuple[float, float, int]]:
    """(x, y, size) of each separate patch."""
    out = []
    for top, bottom in _runs(mask.any(axis=1), row_gap):
        band = mask[top:bottom + 1]
        for left, right in _runs(band.any(axis=0), col_gap):
            ys, xs = np.nonzero(band[:, left:right + 1])
            out.append((left + xs.mean(), top + ys.mean(), int(xs.size)))
    return out


def _without_solid(mask: np.ndarray) -> np.ndarray:
    """Lettering and outlines are thin. A red floor or wall showing between the buttons is not, so it is taken out."""
    import cv2
    k = max(5, round(mask.shape[0] * 0.22)) | 1             # 11 dots at 1080 high: twice as thick as the letters
    m = mask.astype(np.uint8)
    block = np.ones((k, k), np.uint8)
    core = cv2.erode(m, block, borderType=cv2.BORDER_REPLICATE)
    return mask & ~cv2.dilate(core, np.ones((k + 6, k + 6), np.uint8)).astype(bool)


def choice(rgb: np.ndarray, colour: str) -> tuple[float, float] | None:
    """Middle of the green or red dialogue choice, as fractions of the picture. Only the biggest patch counts, so a red
    building behind the row can't drag the middle onto the button next to it. Outlines and text fill little of the row;
    grass or bricks fill far more and are refused."""
    r, g, b = _split(rgb)
    main, x, y = (g, r, b) if colour == "green" else (r, g, b)
    mask = _without_solid((main >= 120) & (main > x + 40) & (main > y + 40))
    if mask.sum() < 30:
        return None
    best = max(_patches(mask, 6, 12), key=lambda p: p[2])
    if best[2] < 30 or best[2] > 0.1 * mask.size:
        return None
    return float(best[0] / rgb.shape[1]), float(best[1] / rgb.shape[0])


def lit_button(rgb: np.ndarray) -> bool:
    """White lettering at full brightness: the button is live, not under a dark veil."""
    return rgb.size > 0 and float((rgb.min(-1) > 175).mean()) >= 0.01


def use_live(rgb: np.ndarray) -> bool:
    """The Inventory's Use is bright, so an item is picked. Without one its word is dim; its corner marks never are."""
    h, w = rgb.shape[:2]
    mid = rgb[h // 5:h * 4 // 5, w // 5:w * 4 // 5]
    return mid.size > 0 and int((mid.min(-1) > 200).sum()) > 4


def window_title(rgb: np.ndarray) -> bool:
    """White lettering on a dark bar: an inventory-style window is up."""
    if rgb.size == 0:
        return False
    a = rgb.astype(np.int16)
    white = (a.min(-1) > 150) & (a.max(-1) - a.min(-1) < 100)       # with a tint over the screen, white is light blue
    rest = a.mean(-1)[~white]
    return 0.06 <= float(white.mean()) <= 0.5 and rest.size > 0 and float(rest.mean()) < 120


def daily_rewards(rgb: np.ndarray) -> str | None:
    """'claim', 'claimed' or None, from the Claim button's box."""
    if rgb.size == 0 or float((rgb.max(axis=2) < 45).mean()) < 0.5:
        return None
    r, g, b = _split(rgb)
    greenish = (g - r > 40) & (g - b > 30) & (b >= r - 5)
    if float((greenish & (g > 200)).mean()) > 0.03:
        return "claim"
    return "claimed" if float((greenish & (g > 90) & (g < 160)).mean()) > 0.03 else None


def collection_open(rgb: np.ndarray) -> bool:
    """Collection is up: thin bright lines run across its list."""
    h, w = rgb.shape[:2]
    v = rgb[h * 2 // 5:, w // 20:w - w // 20].astype(int).min(axis=2)
    if v.shape[0] < 6:
        return False
    line = (v[2:-2] >= v[:-4] + 30) & (v[2:-2] >= v[4:] + 30)
    return int((line.mean(axis=1) >= 0.8).sum()) >= 3


# ------------------------------------------------------------------------------------------------ fishing
def fishing_button(rgb: np.ndarray) -> str | None:
    """'fish' (blue: ready to cast), 'line' (red Exit: the line is out) or None."""
    blue, red = share(rgb, "blue"), share(rgb, "red")
    if blue >= 0.02 and red < 0.005:
        return "fish"
    return "line" if red >= 0.02 and blue < 0.005 else None


def window_body(rgb: np.ndarray) -> bool:
    """A menu's dark body. Pale blue snow, the sky and the sea look like a blue button, but none of them is dark."""
    return share(rgb, "dark") >= 0.5


def window_edge(strip: np.ndarray) -> bool:
    """A white line over a dark body: the top of a real window. A blue sea or a red aura has neither."""
    if strip.shape[0] < 6:
        return False
    light = (strip.min(axis=2) >= 120).mean(axis=1)
    top = max(1, round(len(light) * 7 / 12))
    return bool(light[:top].max() >= 0.9 and light[top:].max() <= 0.3)


def catch_result(title: np.ndarray, cross: np.ndarray) -> str | None:
    """'catch' or 'failed' while the result window is up."""
    if share(cross, "white") >= 0.03 and share(cross, "dark") >= 0.5:
        if share(title, "red") >= 0.05:
            return "failed"
        if share(title, "text") >= 0.03:
            return "catch"
    return None


def bite_level(icon: np.ndarray) -> int:
    """Brightness of the middle of the bite icon: under ~40 idle, ~245 when a fish bites."""
    h, w = icon.shape[:2]
    mid = icon[h * 2 // 5:h * 3 // 5 + 1, w * 2 // 5:w * 3 // 5 + 1]
    return int(np.median(mid.min(axis=-1))) if mid.size else 0


def catch_bar(rgb: np.ndarray) -> bool:
    """The catch progress bar's long light outline."""
    return rgb.size > 0 and bool(((rgb.min(axis=-1) >= 120).mean(axis=1) >= 0.9).any())


def zone_colour(bar: np.ndarray) -> tuple[int, int, int] | None:
    """The reel zone's colour: the most common strong colour just left of the middle, where the zone starts."""
    w = bar.shape[1]
    px = bar[:, w * 186 // 405:w * 206 // 405].reshape(-1, 3).astype(int)
    hi, lo = px.max(axis=1), px.min(axis=1)
    px = px[(lo < 200) & (hi >= 100) & (hi - lo >= 30)]
    if len(px) < 12:
        return None
    q = px // 12
    _, which, count = np.unique(q[:, 0] * 484 + q[:, 1] * 22 + q[:, 2], return_inverse=True, return_counts=True)
    return tuple(int(v) for v in px[which.ravel() == count.argmax()].mean(axis=0))


def zone_width(bar: np.ndarray, colour: tuple[int, int, int], tol: int = 20) -> int:
    """Longest unbroken run of the zone colour on any row, in pixels."""
    near = (np.abs(bar.astype(np.int16) - np.array(colour)) <= tol).all(axis=-1)
    if near.sum() < 6:
        return 0
    edge = np.diff(np.pad(near, ((0, 0), (1, 1))).astype(np.int8), axis=1)
    _, start = np.nonzero(edge == 1)
    _, end = np.nonzero(edge == -1)
    return int((end - start).max())


def shop_open(points: np.ndarray) -> bool:
    """Flarg's shop: its fish points box is dark with cyan digits. It is see-through, so over snow it is less dark."""
    r, g, b = _split(points)
    cyan = float(((b - r > 60) & (g - r > 40) & (b > 110)).mean())
    return 0.03 <= cyan <= 0.35 and float((points.max(-1) < 110).mean()) >= 0.6


def fish_slot(slot: np.ndarray) -> bool:
    """A fish in the first slot of the Sell page: a picture and lettering. Empty, there is only what shines through."""
    v = slot.max(axis=2).astype(np.int16)
    return bool(v.shape[1] > 1 and np.abs(np.diff(v, axis=1)).mean() >= 1.5)


# ------------------------------------------------------------------------------------------------ walking
SIDES = ((0.135, 0.556, 0.208, 0.24), (0.667, 0.556, 0.27, 0.24), (0.135, 0.222, 0.208, 0.24), (0.667, 0.222, 0.219, 0.24))


def scenery(parts: list) -> list[np.ndarray]:
    """The parts of the picture beside the character (SIDES), small and without their brightness."""
    import cv2
    out = []
    for p in parts:
        grey = cv2.cvtColor(np.ascontiguousarray(p), cv2.COLOR_RGB2GRAY)
        small = cv2.resize(grey, (max(1, p.shape[1] // 8), max(1, p.shape[0] // 8)), interpolation=cv2.INTER_AREA).astype(np.float32)
        out.append(small - small.mean())
    return out


def stands_still(before: list, now: list) -> bool | None:
    """Did the character stay where it was? A step changes the scenery a lot, standing changes next to nothing. None when
    it is too dark or too plain to tell."""
    if sum(float(p.std()) >= 8 for p in now) < 2:
        return None
    return sum(float(np.abs(a - b).mean()) < 1.8 for a, b in zip(before, now)) >= 3


def small_grey(frame: np.ndarray, size=(96, 54)) -> np.ndarray:
    """The picture the watchdog compares."""
    import cv2
    step = max(1, min(frame.shape[0] // (size[1] * 4), frame.shape[1] // (size[0] * 4)))      # 16 dots for each small one
    return cv2.cvtColor(cv2.resize(np.ascontiguousarray(frame[::step, ::step]), size, interpolation=cv2.INTER_AREA), cv2.COLOR_RGB2GRAY)
