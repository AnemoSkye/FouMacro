"""Pictures from the live game. Everything but the talk box and its choices is blacked out."""
import json
from pathlib import Path

import cv2
import numpy as np
import pytest

from foumacro.vision import looks
from foumacro.vision.roi import DATA, Roi

SHOTS = Path(__file__).parent / "shots"


def cut(name, x, y, w, h):
    img = cv2.resize(cv2.imread(str(SHOTS / f"{name}.jpg")), (1920, 1080), interpolation=cv2.INTER_CUBIC)
    return cv2.cvtColor(img, cv2.COLOR_BGR2RGB)[y:y + h, x:x + w]


@pytest.mark.parametrize("name", ["talk_sandstorm", "talk_night", "talk_snow"])
def test_leave_is_found_and_not_the_red_floor_beside_it(name):
    """The red floor between Open Shop and Sell Fish used to be clicked instead, so the talk stayed open."""
    row = cut(name, 518, 918, 884, 50)
    green, red = looks.choice(row, "green"), looks.choice(row, "red")
    assert green[0] < 0.4 and 0.8 < red[0] < 0.92


@pytest.mark.parametrize("name", ["snow_field", "night_portal", "red_pillar", "talk_snow"])
def test_snow_sky_and_bricks_are_not_the_fishing_window(name):
    """Pale blue snow used to pass for the blue Fish button, so the walk stopped in the middle of the field."""
    button = looks.fishing_button(cut(name, 767, 821, 168, 27))
    assert not (button and looks.window_body(cut(name, 745, 717, 431, 144)))


@pytest.mark.parametrize("name", ["catch_blue_tint", "catch_snow"])
def test_the_catch_window_is_seen_through_a_tint(name):
    """With a blue tint over the screen its white X is light blue. Unseen, the window stayed open and fishing was over."""
    assert looks.catch_result(cut(name, 798, 331, 324, 50), cut(name, 1100, 329, 27, 27)) == "catch"


@pytest.mark.parametrize("name", ["fish_button", "line_out", "talk_snow", "snow_field"])
def test_no_catch_window_where_there_is_none(name):
    assert looks.catch_result(cut(name, 798, 331, 324, 50), cut(name, 1100, 329, 27, 27)) is None


def test_the_real_fishing_window():
    assert looks.window_body(cut("fish_button", 745, 717, 431, 144))
    assert looks.fishing_button(cut("fish_button", 767, 821, 168, 27)) == "fish"
    assert looks.fishing_button(cut("line_out", 767, 821, 168, 27)) != "fish"


def whole(name):
    return cut(name, 0, 0, 1920, 1080)


def tinted(img):
    """What a night light does to a picture: white turns light blue."""
    return (img * np.array([0.78, 0.9, 1.0])).astype(np.uint8)


def part(img, key):
    left, top, right, bottom = Roi(*json.loads((DATA / "points.json").read_text(encoding="utf-8"))["points"][key]["rect"]).pixels((1920, 1080))
    return img[top:bottom, left:right]


@pytest.mark.parametrize("change", [lambda i: i, tinted])
def test_menus_are_known_with_and_without_a_tint(change):
    """The Inventory was open and went unseen under a tint, so it was clicked again and shut: no item was ever used."""
    seen = {n: change(whole(n)) for n in ("inventory", "shop_snow", "shop_fish", "talk_snow", "snow_field", "stuck_1", "catch_snow")}
    assert [n for n, i in seen.items() if looks.window_title(part(i, "inventory.title"))] == ["inventory"]
    assert [n for n, i in seen.items() if looks.shop_open(part(i, "flarg.points"))] == ["shop_snow", "shop_fish"]


def test_an_empty_slot_with_the_day_shining_through_holds_no_fish():
    assert looks.fish_slot(part(whole("shop_fish"), "flarg.sell_slot1"))
    assert not looks.fish_slot(part(whole("shop_snow"), "flarg.sell_slot1"))


def test_standing_against_the_bridge_post_is_told_from_walking():
    see = lambda n: looks.scenery([(lambda b: whole(n)[b[1]:b[3], b[0]:b[2]])(Roi(*r).pixels((1920, 1080))) for r in looks.SIDES])
    assert looks.stands_still(see("stuck_1"), see("stuck_2")) is True
    assert looks.stands_still(see("walk_1"), see("walk_2")) is False
    assert looks.stands_still([np.zeros((9, 9))] * 4, [np.zeros((9, 9))] * 4) is None      # pitch dark: no telling
