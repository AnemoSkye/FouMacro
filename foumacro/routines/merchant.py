"""Merchants: teleport to one that arrived, open the shop, buy what is on that merchant's list."""
from __future__ import annotations

import logging

from ..core.errors import StepFailed
from ..vision import looks
from ..vision.ocr import closest, has
from .base import Routine, needs_ocr
from .game import Game

log = logging.getLogger("foumacro.routines")

NAMES = ("Jester", "Mari", "Rin")
MARI = ["Void Coin", "Lucky Penny", "Mixed Potion", "Lucky Potion", "Lucky Potion L", "Lucky Potion XL", "Speed Potion",
        "Speed Potion L", "Speed Potion XL", "Fortune Spoid I", "Fortune Spoid II", "Fortune Spoid III", "Gear A", "Gear B"]
JESTER = ["Oblivion Potion", "Heavenly Potion", "Potion of Bound", "Rune of Everything", "Rune of Nothing",
          "Rune of Corruption", "Rune of Galaxy", "Rune of Hell", "Rune of Rainstorm", "Rune of Frost", "Rune of Wind",
          "Strange Potion I", "Strange Potion II", "Random Potion Sack", "Stella's Star", "Stella's Candle",
          "Merchant Tracker", "Lucky Potion", "Speed Potion"]
ITEMS = {"Mari": MARI, "Jester": JESTER, "Rin": sorted(set(MARI + JESTER))}
ALL_ITEMS = sorted(set(MARI + JESTER))
STALE_S = 150.0             # merchants stay about three minutes


class Merchant(Routine):
    key, title, priority, switch = "merchant", "Merchant visit", 15, "merchant.collect_enabled"
    urgent = True

    def __init__(self):
        super().__init__()
        self.arrived: dict[str, float] = {}     # name -> clock.now()

    def listen(self, engine) -> None:
        def came(_, d):
            if d.get("running"):
                self.arrived[d["name"]] = engine.clock.now()
        engine.bus.on("merchant", came)

    def enabled(self, cfg):
        return bool(cfg.get("merchant.enabled")) and super().enabled(cfg)

    def missing(self, engine):
        return needs_ocr(engine, "Merchant buying")

    def reset(self, engine, now):
        super().reset(engine, now)
        self.arrived = {}

    rejoined = reset                            # another server: its merchants are gone

    def _next(self, engine, now) -> str | None:
        for name in engine.cfg.get("merchant.teleport_to"):
            if now - self.arrived.get(name, -1e9) <= STALE_S and engine.cfg.get("merchant.buy").get(name):
                return name
        return None

    def plan(self, engine, now):
        name = self._next(engine, now)
        return self.task(f"Buying from {name}", urgent=True, max_attempts=2, data={"name": name}) if name else None

    def every_s(self, cfg):
        return 0.0

    def failed(self, engine, now):
        name = self._next(engine, now)
        if name:
            self.arrived.pop(name, None)

    def run(self, ctx) -> None:
        g, now = Game(ctx), ctx.clock.now()
        name = self._next(ctx.engine, now)
        if name is None:
            return
        wanted = ctx.cfg.get("merchant.buy")[name]
        if not g.use_item("Merchant Teleporter"):
            self.arrived.pop(name, None)
            raise StepFailed("You have no Merchant Teleporter")
        ctx.sleep(3.0)
        g.close_popups()
        self.open_shop(g)
        bought = []
        try:
            slots = self.read_slots(g, list(dict.fromkeys(ALL_ITEMS + list(wanted))))
            log.info("%s sells: %s", name, ", ".join(slots.values()) or "nothing readable")
            for slot, item in slots.items():
                if item in wanted:
                    n = self.buy(g, slot, item, wanted[item])
                    if n:
                        bought.append(f"{item} x{n}" if isinstance(n, int) else f"{item} (all)")
        finally:
            self.arrived.pop(name, None)
            if not ctx.token.cancelled:
                g.click("merchant.close", 0.8)
                g.leave_talk()
        if bought:
            ctx.engine.bus.emit("bought", who=name, items=bought)
            ctx.engine.bus.emit("count", name=f"Visits to {name}", n=1)

    def open_shop(self, g: Game) -> None:
        g.ctx.step("Talking to the merchant")
        g.await_sample("merchant_prompt")
        if not g.talk(4):
            raise StepFailed("The merchant did not answer. It may have left, or the teleport missed")
        g.press_choice("green")
        if not g.ctx.wait_for(lambda: looks.lit_button(g.grab("merchant.buy")) and not g.talking(), 9, 0.3):
            raise StepFailed("The shop did not open")
        g.ctx.pause(0.7)

    def read_slots(self, g: Game, names: list[str]) -> dict[str, str]:
        g.ctx.step("Reading the shop")
        g.await_sample("merchant_slot")
        out = {}
        for scale in (2.0, 1.0):
            for i in range(1, 6):
                key = f"merchant.slot{i}"
                if key not in out:
                    item = closest(g.read(key, scale), names)
                    if item:
                        out[key] = item
        return dict(sorted(out.items()))

    def buy(self, g: Game, slot: str, item: str, amount) -> int | str:
        """Buy `amount` (None: all there are). The details panel must name the item first: a lost click would buy
        whatever was picked before."""
        g.ctx.step(f"Buying {item}")
        head = g.roi("merchant.detail").part(0, 0, 1, 0.3)
        for scale in (1.0, 2.0, 1.0):
            g.click(slot, 0.35)
            if closest(g.read(head, scale).split("|")[0], ALL_ITEMS) == item or has(g.read(head, scale), item):
                break
        else:
            log.warning("%s skipped: the shop did not show it as picked", item)
            return 0
        want = int(amount) if str(amount or "").isdigit() else None
        if want is None:
            g.click("merchant.max", 0.2)
        else:
            g.click("merchant.amount", 0.1)
            g.type(str(want))
        g.ctx.pause(0.2)
        g.click("merchant.buy", 0.5)

        def answer():
            text = g.read("merchant.answer", 2)
            for word, kind in (("purchased", "ok"), ("sold out", "no"), ("enough", "no"), ("already", "no"), ("error", "no")):
                if has(text, word):
                    return kind
            return None
        got = g.ctx.wait_for(answer, 6, 0.3)
        if got == "ok":
            log.info("Bought %s", item)
            g.ctx.engine.bus.emit("count", name="Merchant items bought", n=1)
            return want or "all"
        log.warning("%s not bought: %s", item, "the shop said no" if got else "no answer from the shop")
        return 0
