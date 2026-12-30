"""The last few things that happened, for the Home page. Only words are kept."""
from __future__ import annotations

import collections

from ..alerts.biomes import pretty

KINDS = ("biome", "item", "incident", "connection", "merchant", "aura_clip", "crafted", "bought")


class News:
    def __init__(self, app):
        self.app = app
        self.rows: collections.deque = collections.deque(maxlen=12)     # [(wall time, words)], newest first
        for kind in KINDS:
            app.bus.on(kind, self._note)

    def _note(self, kind: str, d: dict) -> None:
        """From any thread. The window draws it on its next look."""
        text = {
            "biome": lambda: f"{pretty(d['name'])} started" if d.get("running") else "",
            "item": lambda: f"{d['name']}: {d['how'] or ('worked' if d['outcome'] == 'used' else 'nothing happened')}",
            "incident": lambda: f"{d['item'].title} got stuck. {d['item'].words}",
            "connection": lambda: {"lost": "Roblox disconnected", "back": "Back in your server", "failed": "Couldn't get back in"}[d["what"]],
            "merchant": lambda: f"{d['name']} is here" if d.get("running") else "",
            "aura_clip": lambda: f"Rolled {d['name']}, 1 in {d['odds']:,}",
            "crafted": lambda: f"Crafted {d['item']}",
            "bought": lambda: f"Bought from {d['who']}",
        }[kind]()
        if text:
            self.rows.appendleft((self.app.clock.wall(), text))
