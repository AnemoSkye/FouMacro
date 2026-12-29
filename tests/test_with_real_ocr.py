"""The item and shop steps with the real text reader, on drawn windows. Skipped where RapidOCR is not installed."""
import cv2
import numpy as np
import pytest

from foumacro.core.errors import StepFailed
from foumacro.routines.game import Game
from foumacro.routines.merchant import Merchant

from .fakes import Script

pytest.importorskip("rapidocr_onnxruntime")
SIZE = (1920, 1080)


class Screen:
    """Draws text windows and reacts to clicks and typing."""

    def __init__(self, r):
        self.r, self.seen, self.typed, self.focus = r, 0, "", ""
        r.ocr._installed = True
        r.clock.on_sleep = self.tick
        self.draw()

    def box(self, key):
        return self.r.points.get(key).pixels(SIZE)

    def text(self, key, words, scale=0.5, colour=(255, 255, 255), dy=0.65):
        left, top, right, bottom = self.box(key)
        cv2.putText(self.r.frames.image, words, (left + 5, round(top + (bottom - top) * dy)), cv2.FONT_HERSHEY_DUPLEX,
                    scale, colour, 1, cv2.LINE_AA)

    def tick(self, now):
        sent = self.r.backend.sent
        x = y = 0
        for i, s in enumerate(sent):
            if s[0] == "move":
                x, y = s[1], s[2]
            if i < self.seen:
                continue
            if s == ("mouse", "left", "down"):
                hit = [k for k in self.keys if (lambda b: b[0] <= x <= b[2] and b[1] <= y <= b[3])(self.box(k))]
                for k in hit:
                    self.focus = k
                    self.click(k)
            elif s[0] == "char":
                self.typed += s[1]
            elif s == ("key", "backspace", "down"):
                self.typed = ""
        if len(sent) != self.seen:
            self.seen = len(sent)
            self.r.frames.image[:] = 45
            self.draw()


class Bag(Screen):
    keys = ("side.inventory", "inventory.search", "inventory.slot1", "inventory.use", "inventory.close", "inventory.amount")

    def __init__(self, r, items):
        self.items, self.open, self.picked, self.search = dict(items), False, None, ""
        super().__init__(r)

    def match(self):
        want = self.search.strip("^$").replace("%", "")
        return next((n for n in self.items if n.lower() == want and self.items[n] > 0), None)

    def click(self, key):
        if key == "side.inventory":
            self.open = True
        elif key == "inventory.close":
            self.open = False
        elif key == "inventory.slot1":
            self.picked = self.match()
        elif key == "inventory.use" and self.picked and self.r.clock.now() - getattr(self, "used_at", -9) > 1:
            self.used_at = self.r.clock.now()           # like in the game: it has to recharge, so a second press does nothing
            self.items[self.picked] -= int(self.typed or 1)

    def draw(self):
        if self.focus == "inventory.search":
            self.search = self.typed
        if not self.open:
            return
        self.r.frames.fill(self.r.points.get("inventory.title"), (25, 25, 28))
        self.text("inventory.title", "Inventory", 0.9, dy=0.8)
        self.text("inventory.search", self.search, 0.5, dy=0.8)
        name = self.match()
        if name:
            first, second = name.rsplit(" ", 1)
            self.text("inventory.slot1", first, 0.42, dy=0.42)
            self.text("inventory.slot1", second, 0.42, dy=0.6)
            _, _, right, bottom = self.box("inventory.slot1")               # the count sits bottom right, as in the game
            cv2.putText(self.r.frames.image, f"x{self.items[name]}", (right - 50, bottom - 6), cv2.FONT_HERSHEY_DUPLEX,
                        0.7, (255, 255, 255), 1, cv2.LINE_AA)


def use(rig, item, amount=1, items=None):
    out = []

    def body(ctx):
        try:
            out.append(Game(ctx).use_item(item, amount))
        except StepFailed as e:
            out.append(str(e))
    r = rig(Script(body=body))
    r.start()
    bag = Bag(r, items or {"Strange Controller": 7})
    r.run()
    assert r.left_down() == []
    return out[0], bag


def test_uses_the_item_it_was_asked_for(rig):
    got, bag = use(rig, "Strange Controller")
    assert got is True and bag.items == {"Strange Controller": 6} and not bag.open


def test_uses_an_amount(rig):
    got, bag = use(rig, "Lucky Potion", 25, {"Lucky Potion": 100})
    assert got is True and bag.items == {"Lucky Potion": 75}


def test_none_left_is_not_an_error_and_nothing_else_is_used(rig):
    got, bag = use(rig, "Biome Randomizer")
    assert got is False and bag.items == {"Strange Controller": 7}


class Shop(Screen):
    keys = tuple(f"merchant.slot{i}" for i in range(1, 6)) + ("merchant.buy", "merchant.amount", "merchant.max")
    STOCK = ["Void Coin", "Lucky Penny", "Mixed Potion", "Speed Potion L", "Gear A"]

    def __init__(self, r, lost_clicks=()):
        self.picked, self.bought, self.lost = 4, [], set(lost_clicks)
        super().__init__(r)

    def click(self, key):
        if key.startswith("merchant.slot") and key not in self.lost:
            self.picked = int(key[-1]) - 1
        elif key == "merchant.buy":
            self.bought.append((self.STOCK[self.picked], self.typed))

    def draw(self):
        for i, name in enumerate(self.STOCK, 1):
            self.text(f"merchant.slot{i}", name, 0.65)
        left, top, _, _ = self.box("merchant.detail")
        cv2.putText(self.r.frames.image, f"{self.STOCK[self.picked]} | Rare", (left + 20, top + 40),
                    cv2.FONT_HERSHEY_DUPLEX, 0.9, (255, 255, 255), 1, cv2.LINE_AA)
        if self.bought:
            self.text("merchant.answer", "Successfully purchased!", 0.7, (60, 230, 90), 0.8)


def test_reads_the_shop_and_buys_only_the_right_item(rig):
    out = []

    def body(ctx):
        g, m = Game(ctx), Merchant()
        slots = m.read_slots(g, Shop.STOCK)
        out.append(slots)
        out.append(m.buy(g, "merchant.slot1", "Void Coin", 2))
    r = rig(Script(body=body)).start()
    shop = Shop(r)
    r.run()
    assert list(out[0].values()) == Shop.STOCK
    assert out[1] == 2 and shop.bought == [("Void Coin", "2")]


def test_a_lost_click_never_buys_the_wrong_thing(rig):
    out = []
    r = rig(Script(body=lambda ctx: out.append(Merchant().buy(Game(ctx), "merchant.slot1", "Void Coin", 1)))).start()
    shop = Shop(r, lost_clicks=["merchant.slot1"])
    r.run()
    assert out == [0] and shop.bought == []


def test_text_is_read_where_it_is(rig):
    r = rig()
    r.ocr._installed = True
    img = np.full((200, 600, 3), 30, np.uint8)
    cv2.putText(img, "Radiant Star Drive", (40, 60), cv2.FONT_HERSHEY_DUPLEX, 1, (255, 255, 255), 2, cv2.LINE_AA)
    line = r.ocr.read(img, 2.0)[0]
    assert abs(line.x - 190) < 25 and abs(line.y - 50) < 12
