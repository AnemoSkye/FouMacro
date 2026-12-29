"""Auto-Crafting at Stella's cauldron: walk there, pick the recipe, switch its Auto on, add everything, craft."""
from __future__ import annotations

import logging

import numpy as np

from ..core.errors import StepFailed
from ..vision.ocr import has, is_name
from .base import Routine, needs_ocr
from .game import Game

log = logging.getLogger("foumacro.routines")

CRAFTABLE = ["Heavenly Potion", "Godlike Potion", "Potion of Bound", "Warp Potion", "Fortune Potion I",
             "Fortune Potion II", "Fortune Potion III", "Haste Potion I", "Haste Potion II", "Haste Potion III",
             "Jewelry Potion", "Zombie Potion", "Diver Potion", "Rage Potion", "Forbidden Potion I",
             "Forbidden Potion II", "Forbidden Potion III", "Void Heart"]
AUTO_TINT = 22              # Auto's fill is this much greener than Open Recipe's when it is on


def fill(img: np.ndarray):
    """Middle colour of a button's fill, without its white words."""
    a = img.reshape(-1, 3).astype(int)
    a = a[a.min(axis=1) < 215]
    return np.median(a, axis=0) if len(a) > 20 else None


def auto_state(auto: np.ndarray, plain: np.ndarray) -> str | None:
    """'off', 'add' (green: adds by itself) or 'craft' (teal: adds and crafts), against the plain button beside it."""
    a, b = fill(auto), fill(plain)
    if a is None or b is None:
        return None
    r, g, bl = a - b
    if g - r < AUTO_TINT:
        return "off"
    return "craft" if bl - r > 0.4 * (g - r) else "add"


class Crafting(Routine):
    key, title, priority, switch = "crafting", "Crafting", 50, "crafting.enabled"

    def __init__(self):
        super().__init__()
        self.turn = 0

    def missing(self, engine):
        if not self._list(engine.cfg):
            return "pick at least one item to craft"
        return needs_ocr(engine, "Crafting")

    @staticmethod
    def _list(cfg) -> list[str]:
        items = [i for i in cfg.get("crafting.items") if i in CRAFTABLE]
        if cfg.get("crafting.heavenly_enabled") and "Heavenly Potion" not in items:
            items.insert(0, "Heavenly Potion")
        return items

    def every_s(self, cfg):
        return 60.0 * max(5, float(cfg.get("crafting.turn_min")))

    def plan(self, engine, now):
        if now < self.next_at:
            return None
        items = self._list(engine.cfg)
        return self.task(f"Crafting {items[self.turn % len(items)]}")

    def done(self, engine, now):
        super().done(engine, now)
        self.turn += 1

    failed = done                   # a recipe that won't work gives the next one its turn

    def run(self, ctx) -> None:
        g = Game(ctx)
        items = self._list(ctx.cfg)
        item = items[self.turn % len(items)]
        g.go("cauldron", bool(ctx.cfg.get("fishing.vip")))
        ctx.step("Opening the cauldron")
        for _ in range(3):
            if self.menu_up(g):
                break
            g.interact()
            if ctx.wait_for(lambda: self.menu_up(g), 3, 0.3):
                break
        else:
            raise StepFailed("The crafting menu did not open. The walk may have missed the cauldron")
        try:
            self.pick(g, item)
            self.auto_on(g)
            crafted = self.add_and_craft(g, item)
        finally:
            if not ctx.token.cancelled:
                self.close(g)
        if crafted:
            log.info("Crafted %s", item)
            ctx.engine.bus.emit("crafted", item=item)
            ctx.engine.bus.emit("count", name=f"Crafted {item}", n=1)
        else:
            log.info("%s is not complete yet. Its Auto stays on and keeps adding", item)

    # ---------------------------------------------------------------- the menu
    def menu_up(self, g: Game) -> bool:
        if g.s.matcher.has("craft_menu") and g.s.matcher.seen("craft_menu", g.view()):
            return True
        return has(g.read("craft.bar", 2), "recipe")

    def window_up(self, g: Game) -> bool:
        return has(g.read("craft.window_title", 2), "ingredient")

    def pick(self, g: Game, item: str) -> None:
        g.ctx.step(f"Finding {item}")
        g.await_sample("craft_slot")
        for _ in range(3):
            g.click("craft.search", 0.1)
            g.click("craft.search", 0.1)
            g.type("^" + item.lower() + "$")
            g.tap("enter", 0.05, 0.5)
            row = g.ctx.wait_for(lambda: next((q for q in g.lines("craft.list", 1.5) if is_name(q.text, item)), None), 2.5)
            if row is None:
                continue
            roi = g.roi("craft.list")
            g.click_at(roi.x + row.x * roi.w, roi.y + row.y * roi.h, 0.4)
            if g.ctx.wait_for(lambda: any(is_name(q.text, item) for q in g.lines("craft.picked", 1.5)), 2.5):
                return
        raise StepFailed(f"The recipe for {item} was not found")

    def _auto(self, g: Game) -> str | None:
        """Read three times: flashes behind the see-through buttons can fool one look."""
        reads = []
        for _ in range(8):
            reads.append(auto_state(g.grab("craft.auto"), g.grab("craft.open")))
            if len(reads) >= 3 and reads[-1] and len(set(reads[-3:])) == 1:
                return reads[-1]
            g.ctx.pause(0.3)
        return None

    def auto_on(self, g: Game) -> None:
        """Off -> adds -> adds and crafts. An unsure reading leaves it alone, since one press too many turns it off."""
        g.ctx.step("Switching its Auto on")
        for _ in range(4):
            state = self._auto(g)
            if state == "craft":
                return
            if state is None:
                log.warning("The Auto button could not be read, so it was left as it is")
                return
            g.click("craft.auto", 0.5)
            self.answer_warning(g)
        log.warning("Auto did not turn on fully")

    def answer_warning(self, g: Game) -> bool:
        if not has(g.read("craft.window", 1.5), "warning"):
            return False
        g.click("craft.dont_show", 0.3)
        ready = g.ctx.wait_for(lambda: has(g.read("craft.confirm", 2), "add"), 9, 0.4)     # it counts down first
        if ready:
            g.click("craft.confirm", 0.6)
        return True

    def add_and_craft(self, g: Game, item: str) -> bool:
        g.ctx.step(f"Adding everything for {item}")
        for _ in range(3):
            if self.window_up(g):
                break
            g.click("craft.open", 0.3)
            if g.ctx.wait_for(lambda: self.window_up(g), 2):
                break
        else:
            raise StepFailed("Open Recipe did not open")
        g.click("craft.add_all", 0.5)
        for _ in range(4):                      # one warning for Add Everything, then maybe one per item
            if not self.answer_warning(g):
                break
        g.ctx.step(f"Pressing Craft for {item}")
        g.click("craft.craft", 0.3)

        def said():
            text = g.read("craft.messages", 1.5) + " " + g.read("craft.toasts", 1.5)
            return "yes" if has(text, "crafted") else "no" if has(text, "not enough", "missing") else None
        return g.ctx.wait_for(said, 3.5, 0.3) == "yes"

    def close(self, g: Game) -> None:
        for _ in range(3):
            if self.window_up(g):
                g.click("craft.window_close", 0.4)
            if not self.menu_up(g):
                break
            g.click("craft.close", 0.6)
        g.leave_talk()
