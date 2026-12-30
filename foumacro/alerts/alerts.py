"""Turns what happens into Discord messages. The rules that keep a channel readable:

- One subject, one message. A biome that ends, a merchant that was visited and a disconnect that was solved change the message that
  is already there.
- Small things (items used, crafting, quests, getting unstuck) are collected and sent together.
- Only what you asked to be pinged for makes a sound. Everything else arrives silently.
"""
from __future__ import annotations

import datetime
import logging
import re
import threading

from .. import __version__
from ..core.logbuf import redact
from ..reconnect.links import BadLink, parse
from .biomes import LASTS, RARE, colour, in_list, known, pretty
from .fun import line
from .webhook import HIGH, NORMAL, check_url

log = logging.getLogger("foumacro.alerts")
GOOD, BAD, INFO, GOLD = 0x84D3A4, 0xF28F85, 0x6B7384, 0xE3B04B
MERCHANT_COLOURS = {"Mari": 0xFFD700, "Jester": 0x9B59B6, "Rin": 0xFF8C00}
STAYS_S = 180                   # how long a merchant stays, about
SILENT = 1 << 12                # Discord's flag for a message without a notification
CARD_S = 300.0                  # how often the card of a run is brought up to date
LINES = 15                      # of small news in one message


def spell(seconds: float) -> str:
    s = int(max(0, seconds))
    if s < 60:
        return f"{s} s"
    return f"{s // 60} min {s % 60} s" if s < 600 and s % 60 else f"{s // 60} min" if s < 3600 else f"{s // 3600} h {s % 3600 // 60} min"


class Alerts:
    def __init__(self, cfg, bus, sender, clock, picture=lambda: None, status=lambda: []):
        self.cfg, self.sender, self.clock, self.picture = cfg, sender, clock, picture
        self.status = status                    # -> [(name, value)], how the run is going
        self._last: dict[str, float] = {}
        self._lock = threading.Lock()
        self._small: list[tuple[float, str]] = []       # [(wall time, words)] still to be sent together
        self._biome = ("", 0.0)                 # the one whose message can still be finished, and when it began
        self._away = 0.0                        # wall time of the disconnect
        self._run = self._card_at = 0.0         # wall time the run began; clock time of the last look at its card
        for kind in ("biome", "merchant", "aura_clip", "crafted", "eden", "quests", "connection", "recovery", "run",
                     "bought", "item"):
            bus.on(kind, self._event)
        bus.on("scan", lambda *_: self.tick())

    # ---------------------------------------------------------------- rules
    @property
    def ready(self) -> bool:
        return bool(self.cfg.get("alerts.enabled")) and not check_url(self.cfg.get("alerts.webhook"))

    def wanted(self, kind: str) -> bool:
        return self.ready and bool(self.cfg.get(f"alerts.events.{kind}"))

    def allowed(self, kind: str, key: str = "") -> bool:
        """Is this kind on, and past its cooldown? Counts the alert if so."""
        if not self.wanted(kind):
            return False
        now, slot = self.clock.now(), f"{kind}:{key}"
        if now - self._last.get(slot, -1e9) < float(self.cfg.get(f"alerts.cooldown_s.{kind}") or 0):
            return False
        self._last[slot] = now
        return True

    def mode(self, biome: str) -> str:
        """off, post, everyone or ids for one biome. Auto pings @everyone for the three rare ones and skips Normal."""
        mode = self.cfg.get("alerts.biomes").get(known(biome), "auto")
        if mode == "auto":
            return "everyone" if in_list(biome, RARE) else "off" if known(biome) == "NORMAL" else "post"
        return mode

    def ping(self, mode: str) -> tuple[str, dict]:
        """The message text that pings, and Discord's list of who it may ping (nobody else, whatever the text says)."""
        if mode == "everyone":
            return "@everyone", {"parse": ["everyone"]}
        if mode == "ids":
            ids = re.findall(r"\d{15,21}", self.cfg.get("alerts.ping_ids"))[:20]
            return " ".join(f"<@{i}>" for i in ids), {"parse": [], "users": ids}
        return "", {"parse": []}

    # ---------------------------------------------------------------- messages
    def message(self, title: str, text: str = "", tint: int = INFO, mode: str = "post", fields=(), picture=False,
                name: str = "game.png", silent: bool = False) -> dict:
        content, who = self.ping(mode)
        embed = {"title": title[:256], "color": tint, "footer": {"text": f"FouMacro {__version__}"},
                 "timestamp": datetime.datetime.now(datetime.timezone.utc).isoformat()}
        if text:
            embed["description"] = redact(text)[:4000]
        if fields:
            embed["fields"] = [{"name": n, "value": redact(str(v))[:1000] if n != "Private server" else str(v)[:1000], "inline": True}
                               for n, v in fields[:25]]
        if picture:
            embed["image"] = {"url": f"attachment://{name}"}
        out = {"content": content, "embeds": [embed], "allowed_mentions": who}
        if silent and not content:
            out["flags"] = SILENT
        return out

    def post(self, title, text="", tint=INFO, mode="post", fields=(), picture: bytes | None = None, name="game.png",
             priority=NORMAL, silent=False, slot="") -> None:
        self.sender.put(self.message(title, text, tint, mode, fields, picture is not None, name, silent), picture, priority, slot=slot)

    def change(self, slot, title, text="", tint=INFO, fields=(), anew=False, priority=NORMAL) -> None:
        """Rewrite the message in this slot. `anew`: send it as a new one if it isn't there."""
        self.sender.put(self.message(title, text, tint, fields=fields, silent=True), None, priority, slot=slot, edit=True, anew=anew)

    def shot(self) -> bytes | None:
        return self.picture() if self.cfg.get("alerts.screenshots") else None

    def cheer(self, kind: str) -> str:
        """A cheerful line of its own, if you like those."""
        return f"{line(kind)}\n" if self.cfg.get("alerts.fun") else ""

    def _server(self) -> list:
        if not self.cfg.get("alerts.share_server_link"):
            return []
        try:
            return [("Private server", f"[Join]({parse(self.cfg.get('server.link')).web})")]
        except BadLink:
            return []

    # ---------------------------------------------------------------- small news, together
    def small(self, text: str) -> None:
        with self._lock:
            self._small.append((self.clock.wall(), " ".join(text.split())))
        if not self.cfg.get("alerts.bundle_min"):
            self.flush()

    def flush(self) -> None:
        with self._lock:
            rows, self._small = self._small, []
        if not rows or not self.ready:
            return
        seen: dict[str, list[float]] = {}
        for t, text in rows:
            seen.setdefault(text, []).append(t)
        lines = [f"<t:{int(ts[0])}:t> {text}" + (f" ({len(ts)} times)" if len(ts) > 1 else "") for text, ts in seen.items()]
        more = len(lines) - LINES
        self.post("Small updates", "\n".join(lines[:LINES] + ([f"and {more} more"] if more > 0 else [])), silent=True)

    # ---------------------------------------------------------------- the card of a run
    def tick(self) -> None:
        """About once a second. Costs two comparisons unless something is due."""
        if self._small and self.clock.wall() - self._small[0][0] >= 60 * float(self.cfg.get("alerts.bundle_min")):
            self.flush()
        if self._run and self.clock.now() - self._card_at >= CARD_S:
            self._card_at = self.clock.now()
            if self.wanted("run"):
                self.change("run", "Run in progress", "", GOOD, self._card(), anew=True)

    def _card(self) -> list:
        return [("Started", f"<t:{int(self._run)}:R>"), *self.status(), ("Last update", f"<t:{int(self.clock.wall())}:t>")]

    # ---------------------------------------------------------------- what happens
    def _event(self, kind: str, d: dict) -> None:
        getattr(self, f"_on_{kind}")(d, self.clock.wall())

    def _on_biome(self, d: dict, wall: float) -> None:
        if not d.get("running"):
            return
        before, began = self._biome
        if before and known(before) != known(d["name"]):
            self._biome = ("", 0.0)
            self.change("biome", f"{pretty(before)} is over", f"Started <t:{int(began)}:t>, lasted {spell(wall - began)}")
        mode = self.mode(d["name"])
        if mode == "off" or not self.allowed("biome", known(d["name"])):
            return
        rare, lasts, picture = in_list(d["name"], RARE), LASTS.get(known(d["name"])), self.shot()
        fields = [("Started", f"<t:{int(wall)}:R>"), *([("Ends about", f"<t:{int(wall + lasts)}:R>")] if lasts else []), *self._server()]
        self.post(f"{pretty(d['name'])} has started", self.cheer("rare" if rare else "biome").strip(), colour(d["name"]), mode, fields, picture,
                  priority=HIGH if rare else NORMAL, silent=not rare, slot="biome")
        if picture is None:                     # a message with a picture stays as it is
            self._biome = (d["name"], wall)

    def _on_merchant(self, d: dict, wall: float) -> None:
        if d.get("running") and self.allowed("merchant", d["name"]):
            self.post(f"{d['name']} is here", self.cheer("merchant").strip(), MERCHANT_COLOURS.get(d["name"], GOLD), slot=f"merchant {d['name']}",
                      fields=[("Seen", f"<t:{int(wall)}:R>, {d['how']}"), ("Leaves about", f"<t:{int(wall + STAYS_S)}:R>"), *self._server()])

    def _on_bought(self, d: dict, wall: float) -> None:
        if self.wanted("merchant"):
            self.change(f"merchant {d['who']}", f"Bought from {d['who']}", "\n".join(d["items"]) or "Nothing", GOLD,
                        [("At", f"<t:{int(wall)}:t>")], anew=True)

    def _on_aura_clip(self, d: dict, wall: float) -> None:
        if self.allowed("aura", d["name"]):
            self.post(f"Rolled {d['name']}", self.cheer("aura").strip(), GOLD, picture=self.shot(), priority=HIGH,
                      fields=[("Chance", f"1 in {d['odds']:,}"), ("When", f"<t:{int(wall)}:R>")])

    def _on_eden(self, d: dict, wall: float) -> None:
        if self.allowed("eden", d["what"]):
            signed = d["what"] == "signed"
            self.post("Eden's contract is signed" if signed else "Eden is here", "", GOLD if signed else GOOD, "ids",
                      [("When", f"<t:{int(wall)}:R>"), *self._server()], self.shot())

    def _on_connection(self, d: dict, wall: float) -> None:
        if d["what"] == "lost":
            self._away = wall
            if self.allowed("connection", "lost"):
                self.post("Roblox disconnected", f"{self.cheer('lost')}{d['why']}\nGetting back in now.", BAD, slot="connection")
        elif not self.wanted("connection"):
            return
        elif d["what"] == "back":
            away = f"Away for {spell(wall - self._away)}. " if self._away else ""
            self.change("connection", "Back in your server", f"{away}Reason: {d['why']}", GOOD, anew=True)
        else:
            self.post("Couldn't get back into the server", f"{d['why']}\nFouMacro is waiting for you.", BAD, "ids", priority=HIGH)

    def _on_recovery(self, d: dict, _wall: float) -> None:
        if not self.wanted("recovery"):
            return
        if d["what"] == "broken":
            if self.allowed("recovery", "broken"):
                self.post("FouMacro stopped itself", f"{d['title']} kept getting stuck.\n{d['why']}\n{d['more']}", BAD, "ids",
                          picture=self.shot(), priority=HIGH)
        elif d["what"] == "started":
            self.small(f"{d['title']} got stuck: {d['why']}. Fix: {d['fix']}")
        else:
            self.small(f"{d['title']} didn't work out this time. It tries again on its next turn")

    def _on_item(self, d: dict, _wall: float) -> None:
        if self.wanted("items"):
            self.small(f"{d['name']}: {d['how'] or ('it worked' if d['outcome'] == 'used' else 'nothing happened')}")

    def _on_crafted(self, d: dict, _wall: float) -> None:
        if self.wanted("crafting"):
            self.small(f"Crafted {d['item']}")

    def _on_quests(self, d: dict, _wall: float) -> None:
        if self.wanted("quests"):
            self.small(f"Quest Board: {d['text']}")

    def _on_run(self, d: dict, wall: float) -> None:
        if d["what"] == "started":
            self._run, self._card_at = wall, self.clock.now()
            if self.wanted("run"):
                self.post("Run in progress", "", GOOD, fields=self._card(), silent=True, slot="run")
            return
        self.flush()
        began, self._run, self._biome = self._run, 0.0, ("", 0.0)
        if began and self.wanted("run"):
            self.change("run", "Run ended", f"{d.get('why') or 'Terminated by you'}. It ran for {spell(wall - began)}.", INFO,
                        [r for r in self.status() if r[0] not in ("Doing", "Biome", "Up next")], anew=True)

    def test(self, url: str | None = None) -> tuple[bool, str]:
        """The Test Webhook button. Works with alerts still switched off."""
        return self.sender.post(self.message("It works", "This is where your messages from FouMacro will show up.", GOOD), url=url)
