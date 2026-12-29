"""Key names, with the scan and virtual key codes Windows wants."""
from __future__ import annotations

SCAN = {
    "esc": 0x01, "1": 0x02, "2": 0x03, "3": 0x04, "4": 0x05, "5": 0x06, "6": 0x07, "7": 0x08, "8": 0x09, "9": 0x0A,
    "0": 0x0B, "-": 0x0C, "=": 0x0D, "backspace": 0x0E, "tab": 0x0F, "q": 0x10, "w": 0x11, "e": 0x12, "r": 0x13,
    "t": 0x14, "y": 0x15, "u": 0x16, "i": 0x17, "o": 0x18, "p": 0x19, "enter": 0x1C, "ctrl": 0x1D, "a": 0x1E,
    "s": 0x1F, "d": 0x20, "f": 0x21, "g": 0x22, "h": 0x23, "j": 0x24, "k": 0x25, "l": 0x26, "shift": 0x2A,
    "\\": 0x2B, "z": 0x2C, "x": 0x2D, "c": 0x2E, "v": 0x2F, "b": 0x30, "n": 0x31, "m": 0x32, "/": 0x35, "alt": 0x38,
    "space": 0x39, "f1": 0x3B, "f2": 0x3C, "f3": 0x3D, "f4": 0x3E, "f5": 0x3F, "f6": 0x40, "f7": 0x41, "f8": 0x42,
    "f9": 0x43, "f10": 0x44, "f11": 0x57, "f12": 0x58,
    # extended keys carry 0xE000
    "up": 0xE048, "left": 0xE04B, "right": 0xE04D, "down": 0xE050, "delete": 0xE053, "win": 0xE05B,
}
VK = {**{f"f{i}": 0x6F + i for i in range(1, 13)}, "esc": 0x1B, "win": 0x5B, "shift": 0x10, "ctrl": 0x11, "alt": 0x12,
      "space": 0x20, "enter": 0x0D, "tab": 0x09, "pause": 0x13, "\\": 0xDC,
      **{c: ord(c.upper()) for c in "abcdefghijklmnopqrstuvwxyz0123456789"}}
SWEEP = ("w", "a", "s", "d", "space", "shift", "ctrl", "alt", "win", "e", "f", "o", "r", "esc", "enter", "left", "right",
         "up", "down", "\\")
ALIASES = {" ": "space", "control": "ctrl", "lcontrol": "ctrl", "lshift": "shift", "rshift": "shift", "return": "enter",
           "escape": "esc", "windows": "win", "del": "delete"}


def canon(name: str) -> str:
    """'Space', ' ' and 'SPACE' are one key. ValueError if there is no such key."""
    raw = str(name)
    k = raw.lower() if raw == " " else raw.strip().lower()
    k = ALIASES.get(k, k)
    if k not in SCAN:
        raise ValueError(f"No key called {name!r}")
    return k


def parse_combo(text: str) -> list[str]:
    """'Win+Alt+G' -> ['win', 'alt', 'g']."""
    return [canon(p) for p in text.split("+") if p.strip()]
