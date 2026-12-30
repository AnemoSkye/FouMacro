"""Small tasks that keep a run going: Auto-Roll, Anti-AFK, auras and clips."""
from __future__ import annotations

import json
import logging
import re

from ..core.errors import StepFailed
from ..input.keys import parse_combo
from ..vision import looks
from ..vision.ocr import closest, fold
from ..vision.roi import DATA
from .base import Routine, needs_ocr
from .game import Game

log = logging.getLogger("foumacro.routines")
AURAS: dict[str, list] = json.loads((DATA / "auras.json").read_text(encoding="utf-8"))


def _norm(name: str) -> str:
    return re.sub(r"[^a-z0-9]", "", (name or "").lower())


_BY_NORM = {_norm(n): n for n in AURAS}


def odds(aura: str, biome: str = "") -> int | None:
    """1 in how many, counting the biome's own rate if the aura has one. None for an aura not in the list."""
    name = _BY_NORM.get(_norm(aura))
    if name is None:
        return None
    base, rates = AURAS[name]
    return int(rates.get(_norm(biome), base))


def roll_state(text: str) -> str:
    """'on', 'off' or '' from what the button says: 'Auto roll : OFF'. Anything unclear is ''."""
    m = re.search(r"r[o0u][li1|]{1,2}(.*)$", re.sub(r"[^a-z0-9|]", "", (text or "").lower()))
    said = m.group(1) if m else ""
    return "on" if re.match(r"[o0]n", said) else "off" if re.fullmatch(r"[o0][ftpi]{1,2}", said) else ""


class AutoRoll(Routine):
    """Keeps the game's own Auto Roll switched on. It reads the button, and only clicks when that clearly says OFF twice
    in a row, so it can't switch rolling off by mistake. Your own picture of the button is used if you saved one."""

    key, title, priority, switch, moves = "auto_roll", "Checking Auto Roll", 70, "auto_roll.enabled", False

    def missing(self, engine) -> str:
        return "" if engine.services.matcher.has("roll_off") else needs_ocr(engine, "Reading the Auto Roll button")

    def every_s(self, cfg) -> float:
        return 60.0 * max(1, float(cfg.get("auto_roll.every_min")))

    def run(self, ctx) -> None:
        g, m = Game(ctx), ctx.services.matcher
        if not m.has("roll_off"):
            for _ in range(3):
                if not self._says_off(g):
                    return
                g.click("roll.auto", 0.3)
                g.rest()
                ctx.pause(0.8)                      # look again: someone else's click at the same moment undoes ours
                if roll_state(g.read("roll.auto", 2.0)) == "on":
                    log.info("Auto Roll switched back on")
                    return
            log.warning("Auto Roll would not switch on")
            return
        off = m.match("roll_off", g.view())
        on = m.match("roll_on", g.view()) if m.has("roll_on") else None
        need = float(ctx.cfg.get("vision.threshold"))
        if off is None or off.score < need or (on is not None and on.score >= off.score):
            return
        g.click_at(off.x, off.y, 0.8)
        g.rest()
        log.info("Auto Roll switched back on")

    @staticmethod
    def _says_off(g) -> bool:
        """Twice, half a second apart and read in two sizes: one unlucky reading must not switch rolling off."""
        if roll_state(g.read("roll.auto", 2.0)) != "off":
            return False
        g.ctx.pause(0.5)
        return roll_state(g.read("roll.auto", 1.0)) == "off"


class AntiAfk(Routine):
    """A jump now and then. Skipped while other steps are pressing keys anyway."""

    key, title, priority, switch, moves = "anti_afk", "Anti-AFK jump", 80, "anti_afk.enabled", False

    def every_s(self, cfg) -> float:
        return 60.0 * min(18.0, max(1.0, float(cfg.get("anti_afk.every_min"))))    # Roblox kicks after 20 minutes

    first_s = every_s

    def plan(self, engine, now):
        gap = self.every_s(engine.cfg)
        if engine.guard.last_input and now - engine.guard.last_input < gap:
            self.next_at = max(self.next_at, engine.guard.last_input + gap)
        return super().plan(engine, now)

    def run(self, ctx) -> None:
        g = Game(ctx)
        ctx.sleep(0.2)
        g.tap("space", 0.08, 0.2)
        if ctx.engine.lease.previous:           # you were in another window: give it back
            ctx.services.windows.focus(ctx.engine.lease.previous)


class KeepAura(Routine):
    """Puts your chosen aura back on after a roll replaced it."""

    key, title, priority, switch, moves = "aura", "Putting your aura back on", 45, "aura.keep_enabled", False
    GAP_S = 90.0                # Auto Roll can swap several times in a row

    def __init__(self):
        super().__init__()
        self._off_since = None

    def missing(self, engine) -> str:
        if not engine.cfg.get("aura.keep").strip():
            return "type the aura to keep"
        return needs_ocr(engine, "Keep an aura equipped")

    def plan(self, engine, now):
        worn, want = engine.world.aura, engine.cfg.get("aura.keep")
        if not worn or _norm(worn) == _norm(want):
            self._off_since = None
            return None
        self._off_since = self._off_since or now
        if now - self._off_since < self.GAP_S:
            return None
        return super().plan(engine, now)

    def every_s(self, cfg):
        return self.GAP_S

    def run(self, ctx) -> None:
        g, want = Game(ctx), ctx.cfg.get("aura.keep").strip()
        g.open_side("side.aura")
        g.click("aura.regular_tab", 0.3)
        g.click("aura.search", 0.15)
        plain = re.sub(r"[^\x20-\x7e]+", "", want).split("_")[0].split(":")[0].strip()
        g.type(re.sub(r"[()%.+*?^$\[\]-]", ".", plain.lower()))
        ctx.pause(0.6)
        try:
            for cell in ("aura.cell1", "aura.cell2", "aura.cell3"):
                g.click(cell, 0.5)
                shown = g.read("aura.name", 2)
                if fold(want) not in fold(shown) and closest(shown, AURAS) != want:
                    continue
                img = g.grab("aura.equip")
                if looks.share(img, "red") > looks.share(img, "green"):
                    return                              # the button reads Unequip: it is on already
                g.click("aura.equip", 1.0)
                ctx.world.aura = want
                log.info("Equipped %s", want)
                return
            raise StepFailed(f"{want} was not found in Aura Storage")
        finally:
            if not ctx.token.cancelled:
                g.close_inventory()


class ClipAuras:
    """Presses your own recorder's shortcut when a rare aura is rolled. Needs no window focus, so it is not a task."""

    def __init__(self, engine):
        self.engine = engine
        self._due: list[tuple[float, str]] = []
        engine.bus.on("aura", self._rolled)
        engine.bus.on("scan", self._tick)

    def _rolled(self, _, d) -> None:
        cfg = self.engine.cfg
        n = odds(d["name"], d.get("biome", ""))
        if not d.get("running") or n is None or n < int(cfg.get("aura.clip_min")) or _norm(d["name"]) == _norm(cfg.get("aura.keep")):
            return
        self.engine.bus.emit("aura_clip", name=d["name"], odds=n)
        if cfg.get("aura.clip_enabled"):        # after the cutscene, so the recorder's buffer holds all of it
            self._due.append((self.engine.clock.now() + float(cfg.get("aura.clip_delay_s")), d["name"]))

    def _tick(self, _, d) -> None:
        for item in [q for q in self._due if q[0] <= self.engine.clock.now()]:
            try:
                sent = self.engine.guard.chord(parse_combo(self.engine.cfg.get("aura.clip_keys")))
            except ValueError as e:
                log.warning("Clip shortcut: %s", e)
                sent = True
            if sent:
                self._due.remove(item)
                log.info("Clip shortcut pressed for %s", item[1])
