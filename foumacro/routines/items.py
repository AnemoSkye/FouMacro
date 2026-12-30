"""Items used from the Inventory: Strange Controller and Biome Randomizer, Biome Selector, and potions for a biome."""
from __future__ import annotations

import logging
import re

from ..alerts.biomes import in_list, known, pretty
from ..core.cooldowns import NotYet
from ..core.errors import StepFailed
from ..vision.ocr import closest, has
from .base import Routine, needs_ocr
from .game import Game

log = logging.getLogger("foumacro.routines")

POTIONS = ["Heavenly Potion", "Oblivion Potion", "Godlike Potion", "Transcendent Potion", "Potion of Bound",
           "Warp Potion", "Jewelry Potion", "Zombie Potion", "Rage Potion", "Diver Potion", "Fortune Potion I",
           "Fortune Potion II", "Fortune Potion III", "Haste Potion I", "Haste Potion II", "Haste Potion III",
           "Lucky Potion", "Speed Potion", "Red Moon Potion I", "Red Moon Potion II", "Potion of the Dune",
           "Pump King's Blood", "Tear of the Goddess", "Godly Potion (Zeus)", "Godly Potion (Poseidon)",
           "Godly Potion (Hades)"]
DRIVES = {"STARFALL": "Radiant Star Drive", "HELL": "Infernal Flame Drive", "NULL": "Unknown Void Drive",
          "CORRUPTION": "Corrupt Ruin Drive", "SAND STORM": "Golden Dune Drive", "SNOWY": "Chilling Frost Drive",
          "RAINY": "Abyss Curse Drive", "WINDY": "Raging Gale Drive", "HEAVEN": "Angelic Hymn Drive"}

SELECTOR, SELECTOR_S = "Biome Selector", 3660.0
TOOLS = {                       # what the game itself makes you wait, and the setting for it
    # The Controller goes first: it mostly rolls common biomes, and it used to roll away what the Randomizer had just found
    "Strange Controller": ("items.sc_enabled", "items.sc_every_min", 20),
    "Biome Randomizer": ("items.br_enabled", "items.br_every_min", 35),
}
SAME_AGAIN = {"Strange Controller": 3, "Biome Randomizer": 2}   # rolls in a row that may give the biome it already is
PROOF_S = 15.0                  # the new biome is in Roblox's log well within this
LEARN_S = 60.0                  # after joining, the time to find out which biome it is


def cooldown_s(cfg, tool: str) -> float:
    """Your interval, but never less than the game's own."""
    _, key, least = TOOLS[tool]
    return 60.0 * max(least, float(cfg.get(key)))


def why_not(engine) -> str:
    """Why nothing that changes the biome may be used now, or ''."""
    world, cfg = engine.world, engine.cfg
    if not world.biome:
        waited = engine.clock.now() - max(world.joined_at, engine.started_at)
        return "the biome isn't known yet" if cfg.get("biome_watch.enabled") and waited < LEARN_S else ""
    if in_list(world.biome, cfg.get("items.hold_biomes")):
        return f"{pretty(world.biome)} is a biome you keep"
    only = cfg.get("items.only_biomes")
    if only and not in_list(world.biome, only):
        return f"{pretty(world.biome)} isn't one you want to change"
    return ""


def wait_in(text: str) -> float | None:
    """Seconds left, from 'Ready in 12:34', '12m 34s' or 'on cooldown (56s)'. None if it doesn't say."""
    m = re.search(r"(?:(\d{1,2}):)?(\d{1,2}):(\d{2})", text)
    if m:
        return float(int(m[1] or 0) * 3600 + int(m[2]) * 60 + int(m[3]))
    mins, secs = re.search(r"(\d{1,3})\s*m", text.lower()), re.search(r"(\d{1,2})\s*s", text.lower())
    return float(60 * int(mins[1] if mins else 0) + int(secs[1] if secs else 0)) if mins or secs else None


class StrangeAndRandomizer(Routine):
    """Strange Controller and Biome Randomizer. When each may go is up to the CooldownManager and nobody else: this never
    keeps a timer of its own, and the queue never tries it again by itself."""

    key, title, priority, switch, moves = "sc_br", "Strange Controller and Biome Randomizer", 35, "items.sc_br_enabled", False

    def missing(self, engine):
        return needs_ocr(engine, "Using items")

    @staticmethod
    def due(engine) -> list[str]:
        """The tools that are on and ready."""
        return [t for t, (switch, *_) in TOOLS.items() if engine.cfg.get(switch) and engine.cooldowns.ready(t)]

    def plan(self, engine, now):
        if now < self.next_at or why_not(engine) or not self.due(engine):
            return None
        return self.task(max_attempts=1)

    def every_s(self, cfg):
        return 5.0

    def run(self, ctx) -> None:
        for tool in self.due(ctx.engine):
            if why_not(ctx.engine):         # the one before may have just rolled a biome worth keeping
                return
            use_tool(ctx, tool)


def use_tool(ctx, tool: str) -> str:
    """Use one tool from the Inventory and find out whether it worked. Returns the outcome."""
    engine, world = ctx.engine, ctx.world
    try:
        attempt = engine.cooldowns.attempt(tool, cooldown_s(ctx.cfg, tool))
    except NotYet as e:
        log.debug("%s", e)
        return "waiting"
    g, biome, since = Game(ctx), world.biome, world.biome_at
    try:
        with attempt as a:
            ctx.step(f"Using {tool}")
            g.open_side("side.inventory")
            slot = g.find_item(tool)
            if slot is None:
                g.close_inventory()
                a.missing()
                log.warning("No %s in your inventory", tool)
            else:
                said = g.press_use(slot, a.pressing)
                judge(ctx, g, a, tool, said, biome, since)
    except StepFailed as e:                 # not worth stopping the other jobs for: it has its own wait now
        log.warning("%s: %s", tool, e)
        g.clear_the_way()
    r = engine.cooldowns.record(tool)
    engine.bus.emit("item", name=tool, outcome=r.outcome, how=r.how, before=biome, after=world.biome)
    if r.outcome == "used":
        engine.bus.emit("count", name=tool, n=1)
    return r.outcome


def judge(ctx, g, a, tool: str, said: str, biome: str, since: float) -> None:
    """Did it work? A new biome proves it, but no new biome proves nothing: the Strange Controller rolls by the natural
    odds, so about one time in three it lands on the common biome it already is. That used to count as a failure."""
    world, full = ctx.world, 60.0 * TOOLS[tool][2]
    new_biome = lambda: world.biome_at != since and world.biome != biome
    left = wait_in(said) if said else None
    if said and not new_biome():
        g.close_inventory()
        if left is not None and left >= full - 60:      # the first press took, so the second was told to wait
            a.used("the game started its wait", same=True)
        else:
            a.refused("the game says it is still recharging", left)
        return
    shut = not g.inventory_up()                         # a cutscene takes every window away
    g.close_inventory()
    if ctx.wait_for(new_biome, PROOF_S, 0.5):
        a.used(f"{pretty(biome) if biome else 'unknown'} became {pretty(world.biome)}")
    elif shut:
        a.used("the game played its cutscene")
    elif g.picked and ctx.engine.cooldowns.record(tool).same < SAME_AGAIN[tool]:
        a.used(f"it rolled {pretty(biome)} again" if biome else "no new biome", same=True)
    else:
        a.unproven("the biome did not change")


class BiomeSelector(Routine):
    key, title, priority, switch, moves = "selector", "Biome Selector", 30, "items.selector_enabled", False

    def missing(self, engine):
        return needs_ocr(engine, "Biome Selector")

    def plan(self, engine, now):
        if (now < self.next_at or why_not(engine) or in_list(engine.world.biome, [engine.cfg.get("items.selector_biome")])
                or not engine.cooldowns.ready(SELECTOR)):
            return None
        return self.task(max_attempts=1)

    def every_s(self, cfg):
        return 5.0

    def run(self, ctx) -> None:
        try:
            with ctx.engine.cooldowns.attempt(SELECTOR, SELECTOR_S) as a:
                self._choose(ctx, a)
        except NotYet as e:
            log.debug("%s", e)
            return
        except StepFailed as e:
            log.warning("%s", e)
            Game(ctx).clear_the_way()
        r = ctx.engine.cooldowns.record(SELECTOR)
        ctx.engine.bus.emit("item", name=SELECTOR, outcome=r.outcome, how=r.how, before="", after=ctx.world.biome)

    def _choose(self, ctx, a) -> None:
        g, biome = Game(ctx), known(ctx.cfg.get("items.selector_biome"))
        drive = DRIVES[biome]
        if not g.use_item(SELECTOR):
            a.missing()
            raise StepFailed("You have no Biome Selector")
        ctx.sleep(3.0)
        if not ctx.wait_for(lambda: has(g.read("selector.window", 1), "selector", "drive", "recharging"), 8, 0.5):
            raise StepFailed("The Biome Selector window did not open")
        text = g.read("selector.window", 1)
        if has(text, "recharging", "unstable"):
            g.click("selector.close", 0.5)
            a.refused("still recharging", wait_in(text))
            raise StepFailed("The Biome Selector is still recharging")
        area = g.roi("selector.window")
        hit = None
        for step in range(5):
            hit = next((q for q in g.lines(area) if closest(q.text, DRIVES.values()) == drive), None)
            if hit:
                break
            g.scroll("selector.window", -2)
        if hit is None:
            g.click("selector.close", 0.5)
            raise StepFailed(f"{drive} is not in the list. You may not own it")
        g.click_at(area.x + hit.x * area.w, area.y + hit.y * area.h, 1.6)
        ok = ctx.wait_for(lambda: next((q for q in g.lines(area) if has(q.text, "confirm")), None), 5, 0.5)
        if ok is None or not has(g.read(area, 1), drive):       # never confirm a different Drive
            g.click("selector.close", 0.5)
            raise StepFailed("The Biome Selector did not ask to confirm the right Drive")
        a.pressing()
        g.click_at(area.x + ok.x * area.w, area.y + ok.y * area.h, 1.0)
        ctx.expect_still(15)
        if not ctx.wait_for(lambda: not has(g.read(area, 1), "confirm", "selector", "drive"), 15, 1.0):
            g.click("selector.close", 0.5)
            raise StepFailed("The Biome Selector did not take the choice")
        a.used(f"started {pretty(biome)}")
        log.info("Biome Selector used for %s", pretty(biome))
        ctx.engine.bus.emit("count", name="Biome Selector", n=1)


class AutoPop(Routine):
    """Uses your picked potions once when a biome you picked starts."""

    key, title, priority, switch, moves = "pop", "Using potions for this biome", 10, "items.pop_enabled", False
    urgent = True
    LATE_S = 180.0

    def __init__(self):
        super().__init__()
        self._done_for = -1.0
        self._drunk: dict[str, int] = {}        # for this biome so far, so a job that was cut off never pops them again
        self._drunk_for = -1.0

    def missing(self, engine):
        return needs_ocr(engine, "Using potions")

    def _wanted(self, engine) -> dict:
        for biome, potions in engine.cfg.get("items.pop").items():
            if in_list(engine.world.biome, [biome]) and isinstance(potions, dict):
                return {p: int(n) for p, n in potions.items() if str(n).isdigit() and int(n) > 0}
        return {}

    def plan(self, engine, now):
        w = engine.world
        if not w.biome or w.biome_at == self._done_for or now - w.biome_at > self.LATE_S or not self._wanted(engine):
            return None
        return self.task(f"Using potions for {pretty(w.biome)}", urgent=True)

    def done(self, engine, now):
        self._done_for = engine.world.biome_at

    failed = done

    def run(self, ctx) -> None:
        g, start = Game(ctx), ctx.world.biome_at
        if self._drunk_for != start:
            self._drunk, self._drunk_for = {}, start
        for potion, want in self._wanted(ctx.engine).items():
            want -= self._drunk.get(potion, 0)
            if want <= 0:
                continue
            if ctx.world.biome_at != start:
                return                  # the biome ended: keep the rest
            want = min(want, 300)
            left = chunk = want
            g.open_side("side.inventory")
            slot = g.find_item(potion)
            while slot and left > 0 and chunk > 0:
                if g.use(slot, min(chunk, left)):
                    self._drunk[potion] = self._drunk.get(potion, 0) + min(chunk, left)
                    left -= min(chunk, left)
                    if not g.inventory_up():
                        g.open_side("side.inventory")
                        slot = g.find_item(potion)
                else:
                    chunk //= 2         # more than you own, or more than one Use takes
            used = want - left
            g.close_inventory()
            log.info("Used %d x %s", used, potion) if used else log.warning("Could not use %s", potion)
            if used:
                ctx.engine.bus.emit("count", name=potion, n=used)
