"""The Strange Controller. It rolls by the natural odds, so it often lands on the biome it already is."""
import pytest

from foumacro.routines.game import Game
from foumacro.routines.items import StrangeAndRandomizer
from foumacro.vision.ocr import landed, nearly

from .fakes import Script
from .test_routines import Bag, until

SC, BR = "Strange Controller", "Biome Randomizer"


@pytest.fixture
def tools(rig, monkeypatch):
    def make(refusal="", live=True, br=False):
        monkeypatch.setattr(Game, "find_item", lambda self, name: "inventory.slot1")
        monkeypatch.setattr(Game, "refusal", lambda self: refusal() if callable(refusal) else refusal)
        monkeypatch.setattr("foumacro.vision.looks.use_live", lambda rgb: live)
        r = rig(StrangeAndRandomizer())
        r.cfg.set("items.sc_br_enabled", True)
        r.cfg.set("items.br_enabled", br)
        monkeypatch.setattr(type(r.ocr), "available", property(lambda self: True))
        r.start()
        r.engine.world.set_biome("SNOWY", 1, 1)
        return r
    return make


def hour(r, seconds=3600):
    """When Use was pressed during an hour, in minutes."""
    end, out, n, began = r.clock.now() + seconds, [], 0, r.clock.now()
    while r.clock.now() < end:
        r.engine.step()
        r.clock.advance(2)
        if len(r.kinds("item")) > n:
            n = len(r.kinds("item"))
            out.append((r.clock.now() - began) / 60)
    return out


def test_rolling_the_same_biome_again_counts_as_used(tools):
    """It used to count as a failure: tried again after 5, 10 and 20 minutes, so it went off every 35 instead of every 20."""
    r = tools()
    Bag(r, works=False)
    until(r, lambda: r.kinds("item"))
    row = r.engine.cooldowns.record(SC)
    assert row.outcome == "used" and "Snowy again" in row.how and r.engine.cooldowns.remaining(SC) > 19 * 60


def test_it_goes_off_every_twenty_minutes(tools):
    r = tools()
    Bag(r, works=False)
    times = hour(r)
    assert len(times) == 3 and all(20 <= b - a < 21.5 for a, b in zip(times, times[1:]))


def test_never_a_change_is_not_believed_for_ever(tools):
    r = tools()
    Bag(r, works=False)
    hour(r, 5400)
    assert [d["outcome"] for d in r.kinds("item")][:4] == ["used"] * 3 + ["unproven"]


def test_when_use_never_lit_up_no_change_proves_nothing(tools):
    r = tools(live=False)
    Bag(r, works=False)
    until(r, lambda: r.kinds("item"))
    assert r.engine.cooldowns.record(SC).outcome == "unproven"


def test_a_full_wait_on_screen_means_the_first_press_took(tools):
    r = tools(refusal="On cooldown (19m 58s)")
    Bag(r, works=False)
    until(r, lambda: r.kinds("item"))
    assert r.engine.cooldowns.record(SC).outcome == "used"


def test_a_part_of_the_wait_means_it_was_used_before(tools):
    r = tools(refusal="On cooldown (07:30)")
    Bag(r, works=False)
    until(r, lambda: r.kinds("item"))
    assert r.engine.cooldowns.record(SC).outcome == "refused" and 420 < r.engine.cooldowns.remaining(SC) <= 450


def test_the_controller_goes_before_the_randomizer(tools):
    """The other way round it rolled away the biome the Randomizer had just found."""
    r = tools(br=True)
    Bag(r)
    until(r, lambda: len(r.kinds("item")) == 2)
    assert [d["name"] for d in r.kinds("item")] == [SC, BR]


@pytest.mark.parametrize("read, ok", [("Stronge Controller", True), ("Stronge Controiler", True), ("StrongeControl", True),
                                      ("Strange Potion I", False), ("Biome Randomizer", False), ("", False)])
def test_a_name_with_a_few_letters_misread_is_still_it(read, ok):
    assert nearly(read, SC) is ok


def test_numerals_are_never_guessed():
    assert not nearly("Strange Potion I", "Strange Potion II") and not nearly("Haste Potion II", "Haste Potion III")


@pytest.mark.parametrize("box, ok", [("^strange controller$", True), ("strong", True), ("^stronge contr", True), ("Search...", False),
                                     ("", False)])
def test_a_long_name_is_cut_off_in_the_search_box(box, ok):
    assert landed(box, SC) is ok


def search(rig, monkeypatch, slots, box):
    out = []
    monkeypatch.setattr(Game, "slot_name", lambda self, slot: next(slots) if slot.endswith("1") else "")
    monkeypatch.setattr(Game, "read", lambda self, key, scale=2.0: box)
    r = rig(Script(body=lambda ctx: out.append(Game(ctx).find_item(SC))))
    monkeypatch.setattr(type(r.ocr), "available", property(lambda self: True))
    r.start()
    r.run()
    return out


def test_the_list_may_come_late_or_be_misread_once(rig, monkeypatch):
    """One misread used to mean "none in your inventory", and that meant 40 minutes without it."""
    slots = iter(["", "Heavenly Potion", "Stronge Controiler"] + [""] * 50)
    assert search(rig, monkeypatch, slots, "strange contr") == ["inventory.slot1"]


def test_none_left_is_said_only_after_two_searches(rig, monkeypatch):
    looks = []
    slots = (looks.append(1) or "" for _ in range(99))
    assert search(rig, monkeypatch, slots, "^strange controller$") == [None] and len(looks) == 8


def test_a_miss_is_looked_at_again_in_ten_minutes(rig):
    r = rig()
    with r.engine.cooldowns.attempt(SC, 1200) as a:
        a.missing()
    assert r.engine.cooldowns.remaining(SC) == pytest.approx(600)
