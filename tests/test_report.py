"""The hourly report: only what really happened, inside the hour and while the macro was working."""
import json

import pytest

from foumacro.alerts.alerts import Alerts
from foumacro.alerts.reporter import Reporter, words
from foumacro.core.clock import FakeClock
from foumacro.core.events import EventBus
from foumacro.core.report import build
from foumacro.core.stats import Stats

from .test_alerts import Box
from .test_config_and_privacy import HOOK

T = 1_700_000_000.0


def rows(*events):
    return [(T + t, kind, name, n) for t, kind, name, n in events]


def test_only_the_last_hour_counts():
    r = build(rows((-9000, "run", "started", 1), (-4000, "count", "Fish caught", 500), (-3700, "biome", "HELL", 1),
                   (600, "count", "Fish caught", 30), (900, "biome", "WINDY", 1), (3700, "count", "Fish caught", 99)), T, T + 3600)
    assert r.fish == 30 and r.biomes == {"WINDY": 1}
    assert r.biome_s == {"HELL": 900, "WINDY": 2700}                # what was on when the hour began is known
    assert r.running_s == 3600 and r.uptime == 1 and r.fish_an_hour == 30


def test_pauses_and_stops_are_not_working_time():
    r = build(rows((0, "run", "started", 1), (10, "biome", "RAINY", 1), (600, "run", "paused", 1), (1200, "run", "resumed", 1),
                   (1800, "run", "stopped", 1), (2400, "biome", "HELL", 1)), T, T + 3600)
    assert r.running_s == 1200 and r.runs == [(T, T + 600), (T + 1200, T + 1800)]
    assert r.biome_s == {"RAINY": 590 + 600} and "HELL" not in r.biome_s


def test_items_trouble_and_auras_are_added_up():
    r = build(rows((0, "run", "started", 1), (5, "item", "Strange Controller:used", 1), (6, "item", "Strange Controller:unproven", 1),
                   (7, "item", "Biome Randomizer:used", 1), (10, "stuck", "menu open", 1), (11, "link", "lost", 1),
                   (12, "link", "back", 1), (13, "aura", "A", 5000), (14, "aura", "B", 90000)), T, T + 60)
    assert r.items["Strange Controller"] == {"used": 1, "unproven": 1} and len(r.item_times) == 2
    assert (r.lost, r.back, r.causes, r.auras[0]) == (1, 1, {"menu open": 1}, (90000, "B"))
    text = dict(words(r))
    assert text["Strange Controller"] == "1 worked, 1 didn't"


def test_nothing_happened_is_an_empty_report():
    assert build([], T, T + 3600).empty
    assert build(rows((-50, "run", "stopped", 1)), T, T + 3600).empty


def test_no_hourly_rate_from_a_minute_of_fishing():
    assert build(rows((0, "run", "started", 1), (5, "count", "Fish caught", 3)), T, T + 60).fish_an_hour == 0


def test_a_crash_ends_the_run_where_the_file_ends(tmp_path):
    (tmp_path / "stats.jsonl").write_text("\n".join(json.dumps(q) for q in rows((0, "run", "started", 1), (300, "count", "Fish caught", 1))))
    clock = FakeClock()
    clock.t = 90_000
    assert Stats(EventBus(), clock, tmp_path).running_s("All time") == 300


def setup(rig, **cfg):
    r = rig()
    r.cfg.set("alerts.enabled", True)
    r.cfg.set("alerts.webhook", HOOK)
    r.cfg.set("alerts.events.run", False)
    for k, v in cfg.items():
        r.cfg.set(f"alerts.{k}", v)
    stats, box = Stats(r.bus, r.clock, None), Box()
    return r, Reporter(r.cfg, r.bus, r.clock, stats, Alerts(r.cfg, r.bus, box, r.clock)), box


def test_the_report_goes_out_every_hour_with_its_picture(rig):
    r, _, box = setup(rig)
    r.bus.emit("run", what="started")
    r.bus.emit("biome", name="STARFALL", wall=0, running=True)
    box.out.clear()
    for minute in range(125):
        r.clock.advance(60)
        r.bus.emit("count", name="Fish caught", n=2)
        r.bus.emit("scan", snap=None)
    reports = [(p, pic) for p, pic in box.out if "report" in p["embeds"][0]["title"].lower()]
    assert len(reports) == 2
    payload, picture = reports[0]
    assert picture.startswith(b"\x89PNG") and payload["embeds"][0]["image"]["url"] == "attachment://report.png"
    assert "120 fish" in payload["embeds"][0]["description"] and "fields" not in payload["embeds"][0]      # the picture says the rest
    assert payload["flags"] == 1 << 12
    assert [p["embeds"][0]["title"] for p, _ in box.out if "fish in" in p["embeds"][0]["title"]] == [
        "50 fish in this run", "100 fish in this run", "250 fish in this run"]


def test_a_last_report_when_the_run_ends_but_not_after_a_minute(rig):
    r, _, box = setup(rig, report_card=False)
    r.bus.emit("run", what="started")
    r.clock.advance(60)
    r.bus.emit("run", what="stopped", why="")
    assert box.out == []
    r.bus.emit("run", what="started")
    r.clock.advance(1500)
    r.bus.emit("run", what="killed")
    assert len(box.out) == 1 and "Last report" in box.out[0][0]["embeds"][0]["title"] and box.out[0][1] is None
    assert box.out[0][0]["embeds"][0]["fields"]                 # without the picture, the numbers come as text


def test_no_report_when_it_is_off(rig):
    r, _, box = setup(rig, **{"events.report": False})
    r.bus.emit("run", what="started")
    r.clock.advance(3700)
    r.bus.emit("scan", snap=None)
    assert box.out == []


@pytest.mark.parametrize("events", [(), ((0, "run", "started", 1), (1, "biome", "唱", 1), (2, "biome", "SOMETHING NEW", 1))])
def test_the_picture_can_be_drawn_of_anything(events):
    from foumacro.alerts.report_card import draw
    assert draw(build(rows(*events), T, T + 3600)).startswith(b"\x89PNG")
