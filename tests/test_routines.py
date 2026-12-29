"""Routines played against drawn screens. They prove the logic, not that the live game still looks like this."""
import cv2
import numpy as np
import pytest

from foumacro.core.state import State
from foumacro.input.hotkeys import Hotkeys
from foumacro.input.keys import VK
from foumacro.routines import all_routines
from foumacro.routines.ahk import BadScript, parse
from foumacro.routines.crafting import auto_state
from foumacro.routines.fishing import Fishing
from foumacro.routines.game import ROUTES, Game, search_text
from foumacro.routines.items import AutoPop, StrangeAndRandomizer
from foumacro.routines.memory import Memory, wait_left
from foumacro.routines.places import Chalice, Fischl, quest_kind
from foumacro.routines.upkeep import AntiAfk, AutoRoll, ClipAuras, KeepAura, odds

from .fakes import Script

DARK, BLUE, RED, WHITE = (30, 30, 34), (40, 110, 230), (220, 40, 50), (250, 250, 250)


class Pond:
    """The fishing window: Fish -> line out -> bite -> reel -> result -> Fish."""

    def __init__(self, r, bites=True):
        self.r, self.bites, self.phase, self.since, self.seen, self.width = r, bites, "fish", 0.0, 0, 100.0
        self.clicks = 0
        r.clock.on_sleep = self.tick
        self.paint()

    def go(self, phase):
        self.phase, self.since = phase, self.r.clock.now()

    def tick(self, now):
        sent = self.r.backend.sent
        new, self.seen = sent[self.seen:], len(sent)
        x = y = 0
        for s in sent:
            if s[0] == "move":
                x, y = s[1], s[2]
        for s in new:
            if s != ("mouse", "left", "down"):
                continue
            at = lambda key: (lambda b: b[0] <= x <= b[2] and b[1] <= y <= b[3])(self.r.points.get(key).pixels((1920, 1080)))
            if self.phase == "fish" and at("fishing.button"):
                self.go("line")
            elif self.phase == "line" and at("fishing.button"):
                self.go("fish")
            elif self.phase == "reel":
                self.width, self.clicks = min(120.0, self.width + 60), self.clicks + 1
            elif self.phase == "result" and at("fishing.result_close"):
                self.go("fish")
        if self.phase == "line" and self.bites and now - self.since > 3:
            self.go("bite")
        elif self.phase == "bite" and now - self.since > 0.2:
            self.go("reel")
        elif self.phase == "reel":
            self.width = max(0.0, self.width - 2.5)
            if now - self.since > 3:
                self.go("result")
        self.paint()

    def paint(self):
        f, p = self.r.frames, self.r.points
        f.image[:] = 60
        f.fill(p.get("fishing.icon"), WHITE if self.phase == "bite" else DARK)
        if self.phase == "result":
            f.fill(p.get("fishing.result_title"), DARK)
            f.fill(p.get("fishing.result_title"), WHITE, 0.2)
            f.fill(p.get("fishing.result_x"), DARK)
            f.fill(p.get("fishing.result_x"), WHITE, 0.2)
            return
        f.fill(p.get("fishing.button"), DARK)
        f.fill(p.get("fishing.button"), BLUE if self.phase == "fish" else RED, 0.2)
        if self.phase == "reel":
            f.fill(p.get("fishing.catch_bar"), DARK)
            f.fill(p.get("fishing.catch_bar"), (200, 200, 200), 0.2)
            left, top, right, bottom = p.get("fishing.bar").pixels((1920, 1080))
            f.image[top:bottom, left:right] = DARK
            f.image[top:bottom, left + 186:left + 186 + max(1, round(self.width))] = (200, 80, 160)


def fishing_rig(rig, **pond):
    r = rig(Fishing())
    r.cfg.set("fishing.enabled", True)
    r.start()
    r.engine.world.place = "fishing_spot"
    return r, Pond(r, **pond)


def test_catches_fish_after_fish(rig):
    r, pond = fishing_rig(rig)
    r.run(3)
    counts = [d["name"] for d in r.kinds("count")]
    assert counts == ["Fish caught"] * 3
    assert pond.clicks > 3 and r.left_down() == []
    assert r.engine.world.place == "fishing_spot"


def test_no_bites_leads_back_to_the_shop(rig):
    r, _ = fishing_rig(rig, bites=False)
    r.run(2)
    assert [d["name"] for d in r.kinds("count")] == ["Casts without a bite"] * 2
    assert r.engine.world.place == "unknown"


def test_with_both_selling_settings_off_nothing_is_sold(rig):
    """It used to sell what was in the bag on the first walk, whatever the settings said."""
    from foumacro.routines import fishing
    r, _ = fishing_rig(rig)
    job = r.engine.routines[0]
    sold, left, talks = [], [], []
    r.cfg.set("fishing.full_bag_check", False)
    r.engine.world.moved()
    job.walk_due = True
    game = fishing.Game
    keep = {n: getattr(game, n) for n in ("go", "walk", "answered", "leave_talk", "clear_the_way")}
    try:
        game.go = game.walk = lambda self, *a, **k: None
        game.clear_the_way = lambda self: None
        game.answered = lambda self: talks.append(1) or True
        game.leave_talk = lambda self, skip=False: left.append(1) or True
        job.sell = lambda g: sold.append(1)
        r.run()
    finally:
        for n, f in keep.items():
            setattr(game, n, f)
    assert left and not sold and not job.sell_now
    assert fishing.sells(r.cfg) is False
    r.cfg.set("fishing.sell_every", 5)
    assert fishing.sells(r.cfg) is True


def test_the_line_counts_as_out_even_when_the_red_exit_cannot_be_read(rig):
    """A red sky or aura behind the button hides it. Pressing again would pull the line back in."""
    r, pond = fishing_rig(rig)
    paint = pond.paint

    def hidden():
        paint()
        if pond.phase in ("line", "bite"):
            r.frames.fill(r.points.get("fishing.button"), (60, 60, 60))
    pond.paint = hidden
    r.run(2)
    assert [d["name"] for d in r.kinds("count")] == ["Fish caught"] * 2


def test_a_catch_window_that_cannot_be_read_is_shut_all_the_same(rig):
    """Left open it outlives a reset and hides the Fishing window, so the next walk went on over the edge."""
    r, pond = fishing_rig(rig)
    paint = pond.paint

    def unreadable():
        paint()
        if pond.phase == "result":
            r.frames.image[:] = 60
    pond.paint = unreadable
    r.run(3)
    assert [d["name"] for d in r.kinds("count")] == ["Fish caught"] * 3
    assert r.engine.world.place == "fishing_spot"


class Shop:
    """Flarg's Sell page with some kinds of fish in the bag. The first Sell All click gets lost."""

    def __init__(self, r, kinds):
        self.r, self.kinds, self.asking, self.lost, self.seen = r, kinds, False, 1, 0
        r.clock.on_sleep = self.tick
        self.paint()

    def tick(self, now):
        sent = self.r.backend.sent
        new, self.seen = sent[self.seen:], len(sent)
        if ("mouse", "left", "down") in new:
            x, y = next((s[1], s[2]) for s in reversed(sent) if s[0] == "move")
            at = lambda key: (lambda b: b[0] <= x <= b[2] and b[1] <= y <= b[3])(self.r.points.get(key).pixels((1920, 1080)))
            if self.asking and at("flarg.sell_confirm"):
                self.asking, self.kinds = False, self.kinds - 1
            elif at("flarg.sell_all") and self.kinds:
                self.asking, self.lost = not self.lost, 0
        self.paint()

    def paint(self):
        f, p = self.r.frames, self.r.points
        f.image[:] = 20
        if self.kinds:
            left, top, right, bottom = p.get("flarg.sell_slot1").pixels((1920, 1080))
            f.image[top:bottom, left:right:9] = WHITE
        if self.asking:
            f.fill(p.get("flarg.sell_confirm"), (60, 220, 60), 0.2)


def test_every_kind_of_fish_is_sold_and_a_lost_click_is_made_up_for(rig):
    done = []

    def body(ctx):
        job = Fishing()
        job.sell(Game(ctx))
        done.append(job.sell_now)
    r = rig(Script("sell", body))
    shop = Shop(r, 3)
    r.start()
    r.run()
    assert shop.kinds == 0 and not shop.asking and done == [False]
    assert [d["name"] for d in r.kinds("count")] == ["Sells"]


def test_after_another_job_fishing_goes_on_where_it_was(rig, caplog):
    """No reset, no Collection button and no walk while the Fishing window is still there."""
    import logging
    caplog.set_level(logging.DEBUG, "foumacro")
    r, _ = fishing_rig(rig)
    r.run()
    r.engine.world.moved()                              # an item was used, or you stopped and went on
    r.run(2)
    assert [d["name"] for d in r.kinds("count")] == ["Fish caught"] * 3
    assert "Still at the water" in caplog.text
    assert "Resetting to spawn" not in caplog.text and "Squaring" not in caplog.text


@pytest.mark.parametrize("urgent", [False, True])
def test_only_something_urgent_pulls_the_line_in(rig, urgent):
    """An item can wait until the fish is in. A merchant who leaves in three minutes can't."""
    from foumacro.core.tasks import Task
    r, pond = fishing_rig(rig)
    tick, order = r.clock.on_sleep, []
    r.bus.on("count", lambda k, d: order.append(d["name"]))

    def due(now):
        if pond.phase == "line" and not order and len(r.engine.queue) == 0:
            r.engine.queue.push(Task("other", "Other", lambda ctx: order.append("other"), 20, urgent=urgent, due=now))
        tick(now)
    r.clock.on_sleep = due
    r.run(3)
    assert order[:2] == (["other", "Fish caught"] if urgent else ["Fish caught", "other"])


def test_selling_after_a_number_of_fish_works_next_to_a_full_bag(rig, caplog):
    import logging
    caplog.set_level(logging.INFO, "foumacro")
    r, _ = fishing_rig(rig)
    r.cfg.set("fishing.full_bag_check", True)
    r.cfg.set("fishing.sell_every", 2)
    r.run(2)
    assert "2 fish since the last sale" in caplog.text and r.engine.routines[0].walk_due


def test_a_character_stuck_at_the_bridge_steps_aside_and_the_walk_waits(rig):
    """The scenery only moves while the character does. A post blocks the way until it has stepped 0.3 s to the right."""
    from foumacro.routines import game
    done = []
    picture = np.random.default_rng(1).integers(0, 255, (1080, 4000, 3), np.uint8)
    picture = cv2.resize(cv2.resize(picture, (100, 27)), (4000, 1080))

    def body(ctx):
        ctx.cfg.set("fishing.vip", False)
        events = game.route(ctx.cfg, "fischl")
        began = ctx.clock.now()
        Game(ctx).walk(events, tight=game.bridge(ctx.cfg, "fischl"))
        done.append(ctx.clock.now() - began - events[-1][0])
    r = rig(Script("walk", body))
    state = {"x": 0.0, "aside": 0.0, "last": r.clock.now(), "t0": None}

    def tick(now):
        dt, state["last"] = now - state["last"], now
        held = {k for k, v in {s[1]: s[2] for s in r.backend.sent if s[0] == "key"}.items() if v == "down"}
        if held and state["t0"] is None:
            state["t0"] = now
        at = now - (state["t0"] or now)
        if "d" in held and at > 12:
            state["aside"] += dt
        blocked = at > 12 and state["aside"] < 0.3
        if held and not blocked:
            state["x"] += dt * 60
        r.frames.image = picture[:, int(state["x"]) % 2000:][:, :1920]
    r.clock.on_sleep = tick
    r.frames.image = picture[:, :1920].copy()
    r.start()
    r.run()
    assert done and 0.6 < done[0] < 4 and r.left_down() == []


class Bag:
    """The Inventory as a toggle on its side button, with one item whose count changes when Use is pressed."""

    def __init__(self, r, works=True):
        self.r, self.up, self.used, self.opened, self.works, self.seen = r, False, 0, 0, works, 0
        r.clock.on_sleep = self.tick
        self.paint()

    def tick(self, now):
        sent = self.r.backend.sent
        new, self.seen = sent[self.seen:], len(sent)
        if ("mouse", "left", "down") in new:
            x, y = next((s[1], s[2]) for s in reversed(sent) if s[0] == "move")
            at = lambda key: (lambda b: b[0] <= x <= b[2] and b[1] <= y <= b[3])(self.r.points.get(key).pixels((1920, 1080)))
            if at("side.inventory"):
                self.up, self.opened = not self.up, self.opened + (not self.up)
            elif self.up and at("inventory.close"):
                self.up = False
            elif self.up and at("inventory.use"):
                self.used += 1
                if self.works and self.used % 2 == 0:            # the game rolls another biome
                    self.r.engine.world.set_biome(f"BIOME {self.used}", now, now)
        self.paint()

    def paint(self):
        f, p = self.r.frames, self.r.points
        f.image[:] = 30
        if self.up:
            f.fill(p.get("inventory.title"), (190, 215, 250), 0.25)      # its white title under a blue tint
            if self.works and self.used >= 2:
                f.fill(p.get("inventory.slot1").part(0.3, 0.62, 0.7, 0.38), WHITE, 0.4)


@pytest.mark.parametrize("works", [True, False])
def test_controller_and_randomizer_are_used_from_the_inventory(rig, works, monkeypatch, caplog):
    from foumacro.routines import game
    monkeypatch.setattr(game.Game, "find_item", lambda self, name: "inventory.slot1")
    r = rig(StrangeAndRandomizer())
    r.cfg.set("items.sc_br_enabled", True)
    monkeypatch.setattr(type(r.ocr), "available", property(lambda self: True))
    monkeypatch.setattr(game.Game, "read", lambda self, key, scale=2.0: "Use")
    r.start()
    r.engine.world.set_biome("WINDY", 1, 1)
    bag = Bag(r, works)
    until(r, lambda: r.kinds("item"))
    assert bag.used == 2 and bag.opened == 1 and not bag.up      # one tool, and the next one waits for the gap
    until(r, lambda: len(r.kinds("item")) == 2)
    assert [d["name"] for d in r.kinds("item")] == ["Biome Randomizer", "Strange Controller"] and bag.used == 4
    left = r.engine.cooldowns.remaining
    if works:
        assert {d["outcome"] for d in r.kinds("item")} == {"used"} and len(r.kinds("count")) == 2
        assert left("Biome Randomizer") > 33 * 60 and left("Strange Controller") > 19 * 60
    else:                                                       # no proof: five minutes at the least, never at once
        assert {d["outcome"] for d in r.kinds("item")} == {"unproven"} and r.kinds("count") == []
        assert left("Strange Controller") > 280


def until(r, true, seconds=300):
    end = r.clock.now() + seconds
    while not true():
        assert r.clock.now() < end, "it never happened"
        r.engine.step()


def test_the_tools_never_go_twice_in_a_row_however_often_the_run_is_started(rig, monkeypatch):
    """The 60 second bug: no proof that it worked, a quick retry by the queue, and timers that began at zero with every Start."""
    from foumacro.routines import game
    monkeypatch.setattr(game.Game, "find_item", lambda self, name: "inventory.slot1")
    monkeypatch.setattr(game.Game, "read", lambda self, key, scale=2.0: "")
    r = rig(StrangeAndRandomizer())
    r.cfg.set("items.sc_br_enabled", True)
    r.cfg.set("items.sc_enabled", False)
    monkeypatch.setattr(type(r.ocr), "available", property(lambda self: True))
    r.start()
    r.engine.world.set_biome("WINDY", 1, 1)
    bag, began, pressed = Bag(r, works=False), r.clock.now(), []
    while r.clock.now() < began + 3600:
        before = bag.used
        r.engine.step()
        if bag.used != before:
            pressed.append(r.clock.now() - began)
            assert r.engine.pause() and r.engine.restart()      # you press Stop and Start right after it
            r.engine.world.fresh_join(r.clock.now())            # and it rejoins as well
        r.clock.advance(1)
    gaps = [b - a for a, b in zip(pressed, pressed[1:])]
    assert len(pressed) <= 4 and min(gaps) >= 295 and gaps == sorted(gaps)


def test_a_stop_right_after_the_press_still_counts_as_a_press(rig, monkeypatch):
    from foumacro.routines import game
    monkeypatch.setattr(game.Game, "find_item", lambda self, name: "inventory.slot1")
    monkeypatch.setattr(game.Game, "read", lambda self, key, scale=2.0: "")
    monkeypatch.setattr(game.Game, "inventory_up", lambda self: False)
    monkeypatch.setattr(game.Game, "open_side", lambda self, key: None)
    r = rig(StrangeAndRandomizer())
    r.cfg.set("items.sc_br_enabled", True)
    monkeypatch.setattr(type(r.ocr), "available", property(lambda self: True))
    r.start()
    r.engine.world.set_biome("WINDY", 1, 1)
    r.clock.on_sleep = lambda t: r.engine.cooldowns.record("Biome Randomizer").pressed_at and r.engine.pause()
    until(r, lambda: r.engine.state is State.PAUSED)
    assert r.engine.cooldowns.remaining("Biome Randomizer") > 280 and not r.engine.cooldowns.busy


def full_bag(rig, selling):
    r, pond = fishing_rig(rig)
    job = r.engine.routines[0]
    pond.go = lambda phase: None                 # Fish does nothing
    job.bag_full = lambda g: True
    r.cfg.set("fishing.full_bag_check", selling)
    r.cfg.set("fishing.sell_every", 0)
    r.run()
    return r, job


def test_a_full_bag_without_selling_says_so(rig, caplog):
    r, _ = full_bag(rig, selling=False)
    assert "bag is full and selling is turned off" in caplog.text
    assert "Off to Flarg" not in caplog.text and r.engine.world.place == "fishing_spot"


def test_a_full_bag_with_selling_goes_to_flarg(rig):
    _, job = full_bag(rig, selling=True)
    assert job.sell_now


def test_the_fishing_window_in_the_middle_of_the_screen(rig):
    r, pond = fishing_rig(rig)
    job, p = r.engine.routines[0], r.points
    g = Game.__new__(Game)
    g.s = r.services
    where = lambda key: job.place(g, key, True)
    real_get, paint = p.get, pond.paint
    moved = {"fishing.button", "fishing.icon", "fishing.bar", "fishing.catch_bar"}

    class Moved:
        get = staticmethod(lambda key: where(key) if key in moved else real_get(key))
    pond.r = type("R", (), {"frames": r.frames, "points": Moved, "clock": r.clock, "backend": r.backend})

    def centred():
        paint()
        if pond.phase != "result":
            r.frames.fill(job.top_edge(g), DARK)
            r.frames.fill(job.top_edge(g), WHITE, 0.4)
    pond.paint = centred
    pond.paint()
    r.run(2)
    assert job.centred
    assert [d["name"] for d in r.kinds("count")] == ["Fish caught"] * 2


def walker(rig, answers, water=True):
    """Fishing from spawn with the walks themselves written down. `answers` is what Flarg does on each visit."""
    from foumacro.routines import fishing
    r, _ = fishing_rig(rig)
    job, used, game = r.engine.routines[0], [], fishing.Game
    answers = iter(answers)
    keep = {n: getattr(game, n) for n in ("go", "walk", "answered", "tap", "clear_the_way", "leave_talk")}
    try:
        game.go = lambda self, place, vip: used.append((place, vip))
        game.walk = lambda self, steps, until=None: used.append(("on to the water", len(steps)))
        game.tap = lambda self, *a: None
        game.answered = lambda self: next(answers)
        game.clear_the_way = lambda self: None
        game.leave_talk = lambda self, skip=False: True
        job.at_water = lambda g: water
        job.visit_flarg = lambda g: None
        job.cast = lambda g: False
        r.engine.world.moved()
        job.walk_due = True
        r.run()
    finally:
        for n, f in keep.items():
            setattr(game, n, f)
    return r, used


def test_without_flargs_answer_it_never_walks_on(rig):
    """It used to walk to the water from wherever it stood, and fell off the edge."""
    r, used = walker(rig, [False, False, False])
    assert used == [("flarg", False), ("flarg", False), ("flarg", True)]
    assert r.engine.world.place == "unknown" and r.cfg.get("fishing.vip") is False


def test_the_other_vip_walk_is_kept_when_it_works(rig):
    r, used = walker(rig, [False, False, True])
    assert used[-1][0] == "on to the water" and r.cfg.get("fishing.vip") is True
    assert r.engine.world.place == "fishing_spot"


def test_the_last_stretch_ends_when_the_fishing_window_shows(rig):
    r, _ = fishing_rig(rig)
    job, seen = r.engine.routines[0], []

    def body(ctx):
        g = Game(ctx)
        job.at_water = lambda g: ctx.clock.now() - began > 4.2
        began = ctx.clock.now()
        g.walk(ROUTES["fishing_spot"], until=job.arrived(g, ROUTES["fishing_spot"]))
        seen.append(ctx.clock.now() - began)
    r.engine.routines[:] = [Script("walk", body)]
    r.run()
    assert 4.2 < seen[0] < 4.5 and r.left_down() == []


def test_a_red_building_does_not_move_the_leave_button():
    from foumacro.vision import looks
    row = np.full((50, 884, 3), 25, np.uint8)
    row[20:30, 60:200] = (60, 220, 60)              # Open Shop
    row[18:32, 700:800:2] = (230, 60, 60)           # Leave, thin like letters
    row[5:12, 330:430:3] = (200, 50, 50)            # bricks behind Sell Fish
    x, y = looks.choice(row, "red")
    assert abs(x - 750 / 884) < 0.01 and abs(y - 0.5) < 0.05


def test_a_shop_that_will_not_close_asks_for_a_rejoin(rig):
    from foumacro.routines import game
    r, _ = fishing_rig(rig)
    r.engine.world.moved()
    keep = game.looks.shop_open
    try:
        game.looks.shop_open = lambda img: True
        r.run()
    finally:
        game.looks.shop_open = keep
    lost = [d for d in r.kinds("connection") if d["what"] == "lost"]
    assert lost and "stuck open" in lost[0]["why"]


def test_fishing_gives_way_to_something_more_important(rig):
    r, _ = fishing_rig(rig, bites=False)
    other = Script("other", priority=20)
    r.engine.routines.append(other)
    other.wanted = False
    r.run()
    other.wanted = True
    r.run()
    assert other.runs == 1


class Menus:
    """Collection opens and closes when its buttons are clicked."""

    def __init__(self, r):
        self.r, self.open, self.seen = r, False, 0
        r.clock.on_sleep = self.tick

    def tick(self, now):
        sent = self.r.backend.sent
        new, self.seen = sent[self.seen:], len(sent)
        if ("mouse", "left", "down") not in new:
            return
        x, y = next((s[1], s[2]) for s in reversed(sent) if s[0] == "move")
        inside = lambda key: (lambda b: b[0] <= x <= b[2] and b[1] <= y <= b[3])(self.r.points.get(key).pixels((1920, 1080)))
        if inside("side.collection"):
            self.open = True
        elif inside("collection.exit"):
            self.open = False
        self.r.frames.image[:] = 60
        if self.open:
            left, top, right, bottom = self.r.points.get("collection.list").pixels((1920, 1080))
            for y in range(top + 20, bottom - 5, 60):
                self.r.frames.image[y:y + 2, left:right] = 200


def test_a_trip_resets_squares_the_camera_and_walks(rig):
    job = Script(body=lambda ctx: Game(ctx).go("memory", vip=True))
    r = rig(job).start()
    Menus(r)
    r.run()
    downs = [k for k, how in r.sent() if how == "down"]
    assert downs[:3] == ["esc", "r", "enter"]
    assert downs[3:] == [k for _, how, k in ROUTES["memory_vip"] if how == "down"]
    assert r.left_down() == []


def test_walk_timing_does_not_drift(rig):
    times = []
    job = Script(body=lambda ctx: Game(ctx).walk(ROUTES["grail_vip"]))
    r = rig(job).start()
    real = r.backend.key
    r.backend.key = lambda name, down: (times.append(r.clock.now()), real(name, down))
    r.run()
    want = [t for t, _, _ in ROUTES["grail_vip"]]
    assert max(abs((t - times[0]) - w) for t, w in zip(times, want)) < 0.02


def test_auto_roll_only_clicks_when_it_is_off(rig):
    r = rig(AutoRoll())
    r.cfg.set("auto_roll.enabled", True)
    assert "text reader" in r.engine.routines[0].missing(r.engine)
    off, on = np.full((40, 120, 3), 40, np.uint8), np.full((40, 120, 3), 40, np.uint8)
    cv2.putText(off, "OFF", (20, 30), 0, 1, (220, 90, 90), 3)
    cv2.putText(on, "ON", (20, 30), 0, 1, (90, 220, 90), 3)
    r.matcher.save("roll_off", off, 1080)
    r.matcher.save("roll_on", on, 1080)
    r.start()
    left, top, _, _ = r.points.get("roll.auto").pixels((1920, 1080))
    r.frames.image[top + 5:top + 45, left + 5:left + 125] = on
    r.run()
    assert ("left", "down") not in r.sent("mouse")
    r.frames.image[top + 5:top + 45, left + 5:left + 125] = off
    r.clock.advance(400)
    r.run()
    assert ("left", "down") in r.sent("mouse")


@pytest.mark.parametrize("text, state", [("Auto roll: ON", "on"), ("Auto roll : OFF", "off"), ("Autoroll:0FF", "off"), ("Auto roll:", ""),
                                         ("Quick", ""), ("", ""), ("AutorollON", "on"), ("Auto roil OF", "off")])
def test_what_the_auto_roll_button_says(text, state):
    from foumacro.routines.upkeep import roll_state
    assert roll_state(text) == state


def test_auto_roll_reads_the_button_and_checks_what_the_click_did(rig, monkeypatch):
    """In a real game another click landed at the same moment, and rolling ended up off for a minute."""
    r = rig(AutoRoll())
    r.cfg.set("auto_roll.enabled", True)
    r.ocr._installed = True
    says, clicks = ["OFF"], []

    def click(self, key, settle=0.3):
        clicks.append(key)
        says[0] = "OFF" if len(clicks) == 1 else "ON"           # the first click is undone
    monkeypatch.setattr(Game, "read", lambda self, key, scale=2.0: f"Auto roll : {says[0]}")
    monkeypatch.setattr(Game, "click", click)
    r.start()
    r.run()
    assert clicks == ["roll.auto"] * 2 and says == ["ON"]
    r.clock.advance(400)
    r.run()
    assert len(clicks) == 2


def test_your_own_sample_corrects_a_click(rig):
    """The button moved a little: with a sample saved, the click follows it."""
    r = rig(Script(body=lambda ctx: Game(ctx).click("merchant.buy")))
    pic = np.full((40, 160, 3), 50, np.uint8)
    cv2.putText(pic, "Purchase", (8, 28), 0, 0.9, (240, 240, 240), 2)
    r.matcher.save("merchant_buy", pic, 1080)
    r.start()
    left, top, _, _ = r.points.get("merchant.buy").pixels((1920, 1080))
    r.frames.image[top + 20:top + 60, left + 330:left + 490] = pic
    r.run()
    x, y = [s[1:] for s in r.backend.sent if s[0] == "move"][-1]
    assert abs(x - (left + 410)) <= 1 and abs(y - (top + 40)) <= 1


def test_anti_afk_jumps_and_gives_your_window_back(rig):
    r = rig(AntiAfk()).start()
    r.run()
    assert r.sent() == []
    r.windows.front = 5
    r.clock.advance(301)
    r.run()
    assert r.sent() == [("space", "down"), ("space", "up")] and r.windows.front == 5


def test_held_biome_keeps_the_randomizer_in_the_bag(rig):
    r = rig()
    s = StrangeAndRandomizer()
    s.reset(r.engine, 0)
    r.engine.started_at = r.clock.now()
    assert s.plan(r.engine, 10) is None                 # which biome it is isn't known yet
    r.engine.world.set_biome("GLITCHED", 0, 0)
    assert s.plan(r.engine, 10) is None
    r.engine.world.set_biome("WINDY", 5, 5)
    assert s.plan(r.engine, 10) is not None
    r.cfg.set("items.only_biomes", ["NORMAL"])
    assert s.plan(r.engine, 10) is None
    r.engine.world.set_biome("NORMAL", 6, 6)
    assert s.plan(r.engine, 10) is not None


@pytest.mark.parametrize("said, left", [("Ready in 12:34", 754), ("on cooldown (56s)", 56), ("3m 05s", 185), ("1:02:03", 3723),
                                        ("Use", None), ("", None)])
def test_what_the_game_says_is_left(said, left):
    from foumacro.routines.items import wait_in
    assert wait_in(said) == left


def test_pop_once_per_biome(rig):
    r = rig()
    r.cfg.set("items.pop", {"GLITCHED": {"Lucky Potion": 3, "Speed Potion": 0}})
    p = AutoPop()
    assert p.plan(r.engine, 0) is None
    r.engine.world.set_biome("GLITCHED", 100, 0)
    assert p._wanted(r.engine) == {"Lucky Potion": 3}
    assert p.plan(r.engine, 101).urgent
    p.done(r.engine, 101)
    assert p.plan(r.engine, 102) is None
    r.engine.world.set_biome("WINDY", 200, 0)
    r.engine.world.set_biome("GLITCHED", 300, 0)
    assert p.plan(r.engine, 301) is not None and p.plan(r.engine, 900) is None


def test_chalice_offers_each_biome_once_an_hour(rig):
    r = rig()
    r.cfg.set("chalice.biomes", ["SAND STORM"])
    c = Chalice()
    r.engine.world.set_biome("SANDSTORM", 0, 0)
    assert c.plan(r.engine, 1) is not None
    c.active, c.until = ["SAND STORM"], 3600
    assert c.plan(r.engine, 2) is None and c.plan(r.engine, 3601) is not None


def test_clip_shortcut_after_the_cutscene(rig):
    r = rig()
    r.cfg.set("aura.clip_enabled", True)
    r.cfg.set("aura.clip_min", 300)
    ClipAuras(r.engine)
    r.bus.emit("aura", name="Common", biome="", running=True)
    r.bus.emit("aura", name="Ruby", biome="", running=True)
    r.bus.emit("scan", snap=None)
    assert r.sent() == []
    r.clock.advance(13)
    r.bus.emit("scan", snap=None)
    assert [k for k, how in r.sent() if how == "down"] == ["win", "alt", "g"] and r.left_down() == []
    assert [d["name"] for d in r.kinds("aura_clip")] == ["Ruby"]


def test_odds_count_the_biome():
    assert odds("Wind") == 900 and odds("Wind", "WINDY") == 300 and odds("Nobody") is None


def test_locked_fischl_cards_are_never_visited():
    assert len(Fischl.cards(False, False)) == 6
    assert (3, 1) in Fischl.cards(True, False) and (3, 2) not in Fischl.cards(True, False)


@pytest.mark.parametrize("title, task, kind", [
    ("River Angler", "Cotch 5 common fish.", "fishing"), ("Unique Hunt", "Roll Stormal.", "aura"),
    ("Player Hunt #1", "Kill 5 Players.", "other"), ("Hell Breokthrough", "Roll a biome aura", "biome"),
    ("Meditation I", "Play the game for 10 minutes.", "meditation"), ("Delivery II", "Give Eternal Flame", "other"),
    ("xq7", "", None)])
def test_quest_kinds(title, task, kind):
    assert quest_kind(title, task) == kind


def test_craft_auto_colours():
    plain = np.full((20, 60, 3), (60, 60, 60), np.uint8)
    assert auto_state(plain.copy(), plain) == "off"
    assert auto_state(np.full_like(plain, (60, 110, 64)), plain) == "add"
    assert auto_state(np.full_like(plain, (60, 110, 105)), plain) == "craft"


def test_memory_finds_every_pair():
    rng = np.random.default_rng(3)
    faces = [cv2.GaussianBlur(rng.integers(0, 255, (64, 64, 3), np.uint8), (9, 9), 3) for _ in range(10)]
    faces = [np.clip((f.astype(int) - 128) * 4 + 128, 0, 255).astype(np.uint8) for f in faces]
    deal = list(range(10)) * 2
    rng.shuffle(deal)
    m, turns = Memory(), 0
    while len(m.done) < 20 and turns < 60:
        turns += 1
        a, b = m.known_pair() or (m.first(), None)
        b = m.second(a, faces[deal[a]]) if b is None else b
        assert a != b and a not in m.done and b not in m.done
        m.result(a, b, faces[deal[a]], faces[deal[b]], deal[a] == deal[b])
    assert len(m.done) == 20 and turns <= 20
    assert wait_left("Available after 05h 12m Left") == 5 * 3600 + 12 * 60


def test_ahk_walks_are_read_not_run():
    got = parse("""
        F1::
        Send, {w Down}      ; go
        Sleep, 1200
        Send {a Down}{w Up}
        ; Send {s Down}
        Run, evil.exe
        Sleep 300
        Send {Space}
        Send {a up}
        ; SELL
        Send {d Down}
        Sleep 500
    """)
    assert got["events"] == [[0, "down", "w"], [1.2, "down", "a"], [1.2, "up", "w"], [1.5, "down", "space"],
                             [1.5, "up", "a"], [1.55, "up", "space"]]
    assert got["returns"][-1][1:] == ["up", "d"]                # never left held
    with pytest.raises(BadScript):
        parse("MsgBox hello")


def test_search_text_escapes_marks():
    assert search_text("Godly Potion (Zeus)") == "^godly potion %(zeus%)$"


def test_hotkeys_fire_once_per_press_and_terminate_ignores_modifiers():
    hit, down = [], set()
    h = Hotkeys({"kill": "F4", "stop": "F2", "start": "nonsense"},
                {n: (lambda n=n: hit.append(n)) for n in ("kill", "stop", "start")}, lambda vk: vk in down)

    def press(*keys):
        down.clear()
        h.poll()
        down.update(VK[k] for k in keys)
        h.poll()
        h.poll()
    press("f4")
    assert hit == ["kill"]
    press("f4", "ctrl")
    assert hit == ["kill", "kill"]
    press("f4", "alt")                      # closing a window
    press("f2", "ctrl")
    assert hit == ["kill", "kill"]
    h.muted = True
    press("f2")
    assert "stop" not in hit


def test_every_routine_has_a_real_switch(rig):
    r = rig()
    keys = [x.key for x in all_routines()]
    assert len(keys) == len(set(keys)) == 14
    for x in all_routines():
        assert isinstance(r.cfg.get(x.switch), bool), x.key
        assert x.title and isinstance(x.missing(r.engine), str)


def test_a_night_with_everything_on_leaves_nothing_held(rig):
    """All routines at once on a dead grey screen: steps fail, back off and recover, but never stack or stick."""
    r = rig(*all_routines())
    for x in r.engine.routines:
        r.cfg.set(x.switch, True)
    r.cfg.set("fishing.enabled", True)
    r.cfg.set("eden.enabled", False)
    r.start()
    for _ in range(60):
        r.run()
        keys = [t.key for t in r.engine.queue.waiting()]
        assert len(keys) == len(set(keys))
        assert r.left_down() == [] and r.guard.held == []
        r.clock.advance(20)
    assert r.engine.state is State.RUNNING


assert KeepAura                                 # used through all_routines
