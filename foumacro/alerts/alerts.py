"""Turns engine events into Discord messages: opt-in, with a cooldown per kind."""
from __future__ import annotations

import datetime
import logging
import re

from ..core.logbuf import redact
from ..reconnect.links import BadLink, parse
from .biomes import LASTS, RARE, colour, in_list, known, pretty
from .fun import line
from .webhook import HIGH, NORMAL, check_url

log = logging.getLogger("foumacro.alerts")
GOOD, BAD, INFO, GOLD = 0x5CC98F, 0xE5675F, 0x7F8796, 0xE3B04B
MERCHANT_COLOURS = {"Mari": 0xFFD700, "Jester": 0x9B59B6, "Rin": 0xFF8C00}


class Alerts:
    def __init__(self, cfg, bus, sender, clock, picture=lambda: None):
        self.cfg, self.sender, self.clock, self.picture = cfg, sender, clock, picture
        self._last: dict[str, float] = {}
        for kind in ("biome", "merchant", "aura_clip", "crafted", "eden", "quests", "connection", "recovery", "run",
                     "bought", "item"):
            bus.on(kind, self._event)

    # ---------------------------------------------------------------- rules
    @property
    def ready(self) -> bool:
        return bool(self.cfg.get("alerts.enabled")) and not check_url(self.cfg.get("alerts.webhook"))

    def allowed(self, kind: str, key: str = "") -> bool:
        """Is this kind on, and past its cooldown? Counts the alert if so."""
        if not self.ready or not self.cfg.get(f"alerts.events.{kind}"):
            return False
        now, slot = self.clock.now(), f"{kind}:{key}"
        if now - self._last.get(slot, -1e9) < float(self.cfg.get(f"alerts.cooldown_s.{kind}") or 0):
            return False
        self._last[slot] = now
        return True

    def mode(self, biome: str) -> str:
        """off, post, everyone or ids for one biome. Auto pings @everyone for the three rare ones."""
        mode = self.cfg.get("alerts.biomes").get(known(biome), "auto")
        if mode == "auto":
            return "everyone" if in_list(biome, RARE) else "post"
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
                name: str = "game.png") -> dict:
        content, who = self.ping(mode)
        embed = {"title": title[:256], "color": tint, "footer": {"text": "FouMacro"},
                 "timestamp": datetime.datetime.now(datetime.timezone.utc).isoformat()}
        if text:
            embed["description"] = redact(text)[:2000]
        if fields:
            embed["fields"] = [{"name": n, "value": str(v)[:1000], "inline": True} for n, v in fields[:25]]
        if picture:
            embed["image"] = {"url": f"attachment://{name}"}
        return {"content": content, "embeds": [embed], "allowed_mentions": who}

    def post(self, title, text="", tint=INFO, mode="post", fields=(), picture: bytes | None = None, name="game.png",
             priority=NORMAL) -> None:
        self.sender.put(self.message(title, text, tint, mode, fields, picture is not None, name), picture, priority)

    def send(self, title, text="", tint=INFO, mode="post", fields=(), shot=False, priority=NORMAL) -> None:
        self.post(title, text, tint, mode, fields, self.picture() if shot and self.cfg.get("alerts.screenshots") else None,
                  priority=priority)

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

    def _event(self, kind: str, d: dict) -> None:
        stamp = f"<t:{int(self.clock.wall())}:R>"
        if kind == "biome":
            mode = self.mode(d["name"])
            if d.get("running") and mode != "off" and self.allowed("biome", known(d["name"])):
                rare = in_list(d["name"], RARE)
                lasts = [("Lasts about", f"{seconds // 60} min {seconds % 60:02d} s")] if (seconds := LASTS.get(known(d["name"]))) else []
                self.send(f"{'🚨' if rare else '🌌'} {pretty(d['name'])} biome", self.cheer("rare" if rare else "biome") + f"Started {stamp}",
                          colour(d["name"]), mode, lasts + self._server(), True, HIGH if rare else NORMAL)
        elif kind == "merchant":
            if d.get("running") and self.allowed("merchant", d["name"]):
                self.send(f"🛒 {d['name']} has arrived", f"{self.cheer('merchant')}Seen {stamp} ({d['how']})",
                          MERCHANT_COLOURS.get(d["name"], GOLD), fields=self._server())
        elif kind == "bought" and self.allowed("merchant", "bought"):
            self.send(f"💰 Bought from {d['who']}", "\n".join(d["items"]), GOLD)
        elif kind == "crafted" and self.allowed("crafting", d["item"]):
            self.send(f"🧪 Crafted {d['item']}", self.cheer("crafted") + stamp, GOOD, shot=True)
        elif kind == "aura_clip" and self.allowed("aura", d["name"]):
            self.send(f"✨ Rolled {d['name']}", f"{self.cheer('aura')}1 in {d['odds']:,}\n{stamp}", GOLD, shot=True, priority=HIGH)
        elif kind == "eden" and self.allowed("eden", d["what"]):
            self.send({"seen": "Eden is here", "signed": "Eden's contract signed"}.get(d["what"], "Eden"), stamp,
                      GOLD if d["what"] == "signed" else GOOD, "ids", self._server(), True)
        elif kind == "quests" and self.allowed("quests"):
            self.send("📜 Quest Board visited", d["text"], GOOD)
        elif kind == "item" and self.allowed("items", d["name"]):
            good = d["outcome"] == "used"
            self.send(f"🎲 {d['name']} {'worked' if good else 'did nothing this time'}", d["how"], GOOD if good else INFO)
        elif kind == "connection" and self.allowed("connection", d["what"]):
            title, tint = {"lost": ("🔌 Disconnected", BAD), "back": ("🏠 Back in the server", GOOD),
                           "failed": ("⛔ Could not get back in", BAD)}[d["what"]]
            self.send(title, f"{self.cheer(d['what']) if d['what'] != 'failed' else ''}{d['why']}\n{stamp}", tint,
                      priority=HIGH if d["what"] == "failed" else NORMAL)
        elif kind == "recovery" and self.allowed("recovery", d["what"]):
            if d["what"] == "broken":
                self.send("⛔ FouMacro stopped itself", f"{d['title']} kept getting stuck.\n{d['why']}\n{d['more']}", BAD, "ids",
                          shot=True, priority=HIGH)
            else:
                text = (f"{d['title']} was stuck\n**Why:** {d['why']}\n**What it did:** {d['fix']}" if d["what"] == "started"
                        else f"{d['title']} failed several times and waits for its next turn")
                self.send("🩹 Watchdog stepped in", self.cheer("stuck") + text, GOLD)
        elif kind == "run" and self.allowed("run", d["what"]):
            self.send({"started": "▶️ Macro started", "stopped": "⏹️ Macro stopped", "killed": "⏹️ Run ended"}[d["what"]],
                      d.get("why", ""), INFO)

    def test(self, url: str | None = None) -> tuple[bool, str]:
        """The Test Webhook button. Works with alerts still switched off."""
        return self.sender.post(self.message("FouMacro test", "This webhook works. Alerts will show up here.", GOOD),
                                url=url)
