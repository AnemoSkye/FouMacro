"""The cheerful lines. Picked by what happened, never making anything up about your numbers."""
from __future__ import annotations

import random

LINES = {
    "rare": ("Everybody up, this is not a drill", "Drop the snack, grab the mouse", "The one you've been waiting for",
             "Your luck called. It's here"),
    "biome": ("New sky, new chances", "The scenery changed", "Fresh weather just rolled in"),
    "merchant": ("Shop's open, wallet out", "A visitor with a big bag", "Quick, before the stand packs up"),
    "aura": ("Now that's a flex", "Screenshot or it didn't happen", "The dice were listening"),
    "back": ("Did you miss me?", "Back like nothing happened", "Reel me back in, we're home"),
    "lost": ("Roblox tripped over the cable", "The server blinked first"),
    "stuck": ("Got tangled for a second, sorting it out", "Shook it off"),
    "crafted": ("Fresh out of the cauldron", "Smells like luck"),
    "fish": ("Flarg is sweating", "The pond is filing a complaint", "Bucket's getting heavy", "Hook, line and profit"),
    "uptime": ("Still going, no coffee needed", "Sleep is for players"),
    "slow": ("A quiet one. The next hour owes you", "Patience is a rod skill too"),
    "good": ("Now that's an hour's work", "Numbers go up, we like that"),
}


def line(kind: str, seed=None) -> str:
    rows = LINES.get(kind) or ("",)
    return random.Random(seed).choice(rows)
