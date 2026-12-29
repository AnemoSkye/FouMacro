"""Longer trips: Eden, the Grail (Chalice boost), Fischl's daily shop, the Quest Board."""
from __future__ import annotations

import logging
import re

import cv2
import numpy as np

from ..alerts.biomes import in_list, known, pretty
from ..core.errors import StepFailed
from ..vision.ocr import closest, fold, has
from ..vision.roi import Roi
from .base import Routine, needs_ocr
from .game import Game, bridge, route

log = logging.getLogger("foumacro.routines")

EDEN_SCALES = tuple(round(s, 3) for s in np.linspace(0.5, 1.5, 15))


class Eden(Routine):
    """Looks for Eden every few seconds and tells you. With Walk on, goes there and takes the contract."""

    key, title, priority, switch = "eden", "Looking for Eden", 60, "eden.enabled"
    REST_S, LOOK_S = 90.0, 4.0

    def __init__(self):
        super().__init__()
        self.moves = False

    def missing(self, engine):
        if engine.cfg.get("fishing.enabled"):
            return "fishing and Eden can't run together, so turn one of them off"
        return "" if engine.services.matcher.has("eden") else "its picture is missing"

    def plan(self, engine, now):
        """The looking happens here, on a quarter-size picture: it needs no input, so Roblox is not pulled forward."""
        if now < self.next_at:
            return None
        self.next_at = now + self.LOOK_S
        snap = engine.services.detector.last
        if snap.window is None or snap.screen != "in_game" or engine.services.windows.foreground() != snap.window.hwnd:
            return None
        frame = engine.services.detector.frame()
        if frame is None:
            return None
        little = cv2.resize(np.ascontiguousarray(frame), (480, 270), interpolation=cv2.INTER_AREA)
        return self.task("Eden is here") if engine.services.matcher.seen("eden", little, 0.75, EDEN_SCALES) else None

    def every_s(self, cfg):
        return self.REST_S

    def run(self, ctx) -> None:
        g = Game(ctx)
        log.info("Eden is on screen")
        ctx.engine.bus.emit("eden", what="seen")
        ctx.engine.bus.emit("count", name="Eden seen", n=1)
        ctx.expect_still(60)
        ctx.sleep(25)                   # its entrance has to finish first
        if not ctx.cfg.get("eden.walk"):
            return
        for go in range(3):
            if go:
                g.respawn()
                if not g.use_item("Portable Crack"):
                    raise StepFailed("Walking to Eden again needs a Portable Crack, and you have none")
                ctx.sleep(3)
            g.square_camera()
            g.look_drag(50, 5)
            ctx.step("Walking to Eden")
            g.walk(route(ctx.cfg, "eden"))
            g.interact()
            ctx.sleep(5)
            g.click("eden.contract", 0.5)
            if not ctx.services.ocr.available or ctx.wait_for(
                    lambda: has(ctx.services.ocr.text(g.frame()), "contract", "signed"), 40, 2):
                ctx.engine.bus.emit("eden", what="signed")
                return
        raise StepFailed("The contract was not seen after three walks")


BOOST = {"WINDY": "Wind Essence", "SNOWY": "Icicle", "RAINY": "Rainy Bottle", "SAND STORM": "Hour Glass",
         "HELL": "Eternal Flame", "STARFALL": "Piece of Star", "HEAVEN": "Feather Vial", "CORRUPTION": "Curruptaine",
         "NULL": "NULL"}


class Chalice(Routine):
    """Offers the biome's item at the Grail when a biome you picked starts. Each biome counts once per hour of boost."""

    key, title, priority, switch = "chalice", "Offering at the Grail", 25, "chalice.enabled"
    HOUR = 3600.0

    def __init__(self):
        super().__init__()
        self.active: list[str] = []
        self.until = 0.0
        self._tried = -1.0

    def missing(self, engine):
        return "" if engine.cfg.get("chalice.biomes") else "pick at least one biome"

    def plan(self, engine, now):
        if now >= self.until:
            self.active = []
        biome = known(engine.world.biome)
        if (biome not in BOOST or biome in self.active or engine.world.biome_at == self._tried
                or not in_list(biome, engine.cfg.get("chalice.biomes"))):
            return None
        return self.task(f"Offering {BOOST[biome]} at the Grail", max_attempts=2)

    def failed(self, engine, now):
        self._tried = engine.world.biome_at

    def every_s(self, cfg):
        return 0.0

    def run(self, ctx) -> None:
        g, biome = Game(ctx), known(ctx.world.biome)
        if biome not in BOOST or biome in self.active:
            return
        started = ctx.world.biome_at
        g.respawn() if ctx.world.place != "spawn" else None
        g.square_camera()
        ctx.step("Walking to the Grail")
        vip = bool(ctx.cfg.get("fishing.vip"))
        g.walk(route(ctx.cfg, "grail", vip), until=lambda: ctx.world.biome_at != started, tight=bridge(ctx.cfg, "grail", vip))
        if ctx.world.biome_at != started:
            log.info("%s ended on the way to the Grail", pretty(biome))
            return
        g.look_drag(50, 30)             # straight down, so a small miss still shows the prompt
        if ctx.services.ocr.available:
            area = Roi(0.15, 0.15, 0.7, 0.7)
            if not ctx.wait_for(lambda: has(g.read(area, 1), "required", "offer"), 4, 0.5):
                raise StepFailed("The Grail's Offer prompt did not show")
        g.interact()
        ctx.sleep(2)
        self.active.append(biome)
        self.until = ctx.clock.now() + self.HOUR
        log.info("Offered for %s. The boost now holds %s", pretty(biome), ", ".join(map(pretty, self.active)))
        ctx.engine.bus.emit("count", name="Chalice offers", n=1)


FISCHL_ITEMS = ["Lucky Potion", "Lucky Potion L", "Lucky Potion XL", "Fortune Potion I", "Fortune Potion II",
                "Fortune Potion III", "Speed Potion", "Speed Potion L", "Speed Potion XL", "Haste Potion I",
                "Haste Potion II", "Haste Potion III", "Mixed Potion", "Rage Potion", "Diver Potion", "Jewelry Potion",
                "Zombie Potion", "Godly Potion (Zeus)", "Godly Potion (Hades)", "Godly Potion (Poseidon)",
                "Potion of Bound", "Heavenly Potion", "Godlike Potion", "Oblivion Potion", "Strange Potion I",
                "Strange Potion II", "Warp Potion", "Stella's Candle", "Portable Device", "Rune of Eclipse"]


class Fischl(Routine):
    """Fischl's daily shop, once a day, paid in Coins. A locked card is never clicked: its lock asks for Robux."""

    key, title, priority, switch = "fischl", "Fischl's daily shop", 60, "fischl.enabled"

    def __init__(self):
        super().__init__()
        self.left_s = 86400.0

    def missing(self, engine):
        return needs_ocr(engine, "Fischl's shop")

    def every_s(self, cfg):
        return self.left_s + 120

    retry_s = 3600.0

    @staticmethod
    def cards(vip: bool, plus: bool) -> list[tuple[int, int]]:
        """Pages 1 and 2 are for everyone. On page 3 the left card needs VIP and the other two VIP+."""
        return [(p, i) for p in (1, 2) for i in (1, 2, 3)] + [(3, 1)] * vip + [(3, 2), (3, 3)] * plus

    def run(self, ctx) -> None:
        g, cfg = Game(ctx), ctx.cfg
        g.go("fischl", bool(cfg.get("fishing.vip")))
        up = lambda: has(g.read("fischl.title", 1.5), "daily")
        if g.talk(3):
            g.press_choice("green")
        if not ctx.wait_for(up, 6, 0.4):
            raise StepFailed("Fischl's shop did not open")
        bought, page = 0, 1
        try:
            m = re.search(r"(\d{1,2})\D+(\d{2})\D+(\d{2})", g.read("fischl.timer", 2).replace("o", "0").replace("O", "0"))
            self.left_s = float(int(m[1]) * 3600 + int(m[2]) * 60 + int(m[3])) if m else 86400.0
            for p, i in self.cards(bool(cfg.get("fischl.vip")), bool(cfg.get("fischl.vip_plus"))):
                while page < p:
                    g.click("fischl.next", 1.0)
                    page += 1
                card = g.roi(f"fischl.card{i}")
                g.click(card.part(0.02, 0.4, 0.08, 0.1), 1.6)          # its empty edge: turns a hidden card over
                item = closest(re.sub(r"\[.*", "", g.read(f"fischl.name{i}", 2)), FISCHL_ITEMS)
                if item is None or item in cfg.get("fischl.skip"):
                    continue                                          # an unread card is never bought
                g.click(f"fischl.coins{i}", 2.0)
                bought += 1
                log.info("Fischl: pressed buy on %s", item)
        finally:
            if not ctx.token.cancelled:
                g.click("fischl.close", 0.5)
                g.leave_talk()
        ctx.engine.bus.emit("count", name="Fischl cards bought", n=bought)


QUEST_KINDS = {"aura": "Aura Hunt", "biome": "Biome Breakthrough", "meditation": "Meditation", "fishing": "Fishing"}
_TITLE, _TASK, _BUTTONS = (0.02, 0.04, 0.6, 0.11), (0.05, 0.31, 0.9, 0.29), (0.04, 0.9, 0.92, 0.09)
_ACCEPT, _DISMISS = (0.06, 0.915, 0.41, 0.06), (0.53, 0.915, 0.41, 0.06)


def quest_kind(title: str, task: str = "") -> str | None:
    """Which kind a paper is: one of QUEST_KINDS, 'other' (deliveries, hunts for players...) or None if unread."""
    if has(title, "breakthrough"):
        return "biome"
    if has(title, "delivery", "player", "finding", "resonance", "symbol") or has(task, "kill", "clover", "offer"):
        return "other"
    if has(title, "angler", "rookie", "hunter", "fisher") or has(task, "trash") or fold(task).startswith(fold("catch")):
        return "fishing"
    if has(title, "meditation") or has(task, "play the game"):
        return "meditation"
    if has(title, "hunt"):
        return "aura"
    return None


class QuestBoard(Routine):
    """Claims finished quests, then takes the kinds that finish by themselves while the macro runs."""

    key, title, priority, switch = "quests", "Quest Board", 65, "quests.enabled"
    retry_s = 900.0
    MOST = 3

    def missing(self, engine):
        return needs_ocr(engine, "Quest Board")

    def every_s(self, cfg):
        return 3600.0

    def _paper(self, g: Game) -> tuple[str, str, str]:
        p = g.roi("quest.panel")
        for _ in range(3):
            got = tuple(g.read(p.part(*part), 1.5) for part in (_TITLE, _TASK, _BUTTONS))
            if got[0] and has(got[2], "dismiss"):
                return got
            g.ctx.pause(0.5)            # still sliding in
        return got

    def _claim_lit(self, g: Game) -> bool:
        a = g.grab(g.roi("quest.panel").part(*_ACCEPT)).astype(int)
        hi = a.max(axis=2)
        return float(((hi > 200) & (hi - a.min(axis=2) > 100)).mean()) > 0.02

    def run(self, ctx) -> None:
        g, cfg = Game(ctx), ctx.cfg
        g.go("quest_board", bool(cfg.get("fishing.vip")))
        with ctx.guard.holding(ctx.token, "left"):      # the walk ends backwards: turn round to see the board
            ctx.sleep(1.5)
        ctx.pause(0.5)
        panel = g.roi("quest.panel")
        up = lambda: has(g.read(panel.part(0.05, 0.2, 0.9, 0.13), 1.5), "objective", "object")
        for _ in range(2):
            g.interact()
            if ctx.wait_for(up, 4, 0.4):
                break
        else:
            raise StepFailed("The Quest Board did not open. The walk may have missed it")
        claimed, taken, dismissed, seen = [], [], [], []
        active = 0
        for _ in range(12):
            title, task, buttons = self._paper(g)
            if not title or fold(title) in seen:
                break                                   # unreadable, or once all the way round
            kind = quest_kind(title, task)
            press = None
            if has(buttons, "claim"):
                if self._claim_lit(g):
                    press, to = _ACCEPT, claimed
                else:
                    active += 1
            elif has(buttons, "accept"):
                if kind in cfg.get("quests.kinds") and active + len(taken) < self.MOST:
                    press, to = _ACCEPT, taken
                elif kind is not None and kind not in cfg.get("quests.kinds") and cfg.get("quests.dismiss"):
                    press, to = _DISMISS, dismissed
            if press:
                g.click(panel.part(*press), 2.0)
                to.append(title)
                log.info("Quest Board: %s %s", "claimed" if to is claimed else "took" if to is taken else "dismissed", title)
                if to is not taken:
                    continue                            # the paper left, the next one slides in
            seen.append(fold(title))
            g.click("quest.next", 1.0)
        g.click_at(0.5, 0.87, 0.8)                      # below the board: closes it
        if claimed or taken or dismissed:
            text = "\n".join(f"{what}: {', '.join(names)}" for what, names in
                             (("Claimed", claimed), ("Took", taken), ("Dismissed", dismissed)) if names)
            ctx.engine.bus.emit("quests", text=text)
            ctx.engine.bus.emit("count", name="Quests claimed", n=len(claimed))
