import json
import os
import time

import cv2
import numpy as np
import pytest

from foumacro.vision import looks
from foumacro.vision.capture import crop
from foumacro.vision.detector import merchant_in
from foumacro.vision.ocr import Line, closest, has, is_name, number, reading_order
from foumacro.vision.robloxlog import LogTail, parse
from foumacro.vision.roi import Points, Roi


def test_regions_scale_with_the_window(rig):
    p = Points(rig().cfg)
    left, top, right, bottom = p.get("fishing.button").pixels((1920, 1080))
    assert (left, top, right, bottom) == (767, 821, 935, 848)
    big = p.get("fishing.button").pixels((2560, 1440))
    assert all(abs(b - a * 4 / 3) <= 1 for a, b in zip((left, top, right, bottom), big))


def test_every_shipped_region_is_inside_the_window(rig):
    p = Points(rig().cfg)
    assert len(p.known) > 100
    for q in p.known.values():
        assert 0 <= q.default.x < q.default.x + q.default.w <= 1.001, q.key


def test_calibration_overrides_and_resets(rig):
    r = rig()
    mine = Roi.from_pixels((192, 108, 384, 216), (1920, 1080))
    r.points.set("title.start", mine)
    assert r.points.get("title.start") == mine == Roi(0.1, 0.1, 0.1, 0.1)
    assert r.points.is_custom("title.start")
    r.points.reset("title.start")
    assert r.points.get("title.start") == r.points.known["title.start"].default
    r.cfg.set("calibration.rois", {"title.start": [5, 5, 5, 5]})        # a bad hand edit
    assert r.points.get("title.start") == r.points.known["title.start"].default


def _button(rng):
    img = np.full((60, 200, 3), 40, np.uint8)
    cv2.putText(img, "START", (30, 42), cv2.FONT_HERSHEY_SIMPLEX, 1.2, (230, 230, 230), 3)
    return img


@pytest.mark.parametrize("size", [(1920, 1080), (2560, 1440), (1366, 768)])
def test_a_sample_is_found_at_any_window_size(rig, size):
    r = rig()
    r.matcher.save("start", _button(None), 1080)
    w, h = size
    k = h / 1080
    frame = np.random.default_rng(1).integers(0, 60, (h, w, 3), np.uint8)
    pic = cv2.resize(_button(None), None, fx=k, fy=k, interpolation=cv2.INTER_AREA)
    x, y = round(0.05 * w), round(0.90 * h)
    frame[y:y + pic.shape[0], x:x + pic.shape[1]] = pic
    m = r.matcher.seen("start", frame, scales=(0.95, 1.0, 1.05))
    assert m and abs(m.x * w - (x + pic.shape[1] / 2)) < 4 and abs(m.y * h - (y + pic.shape[0] / 2)) < 4
    assert r.matcher.seen("start", np.full((h, w, 3), 50, np.uint8)) is None


def test_start_button_by_colour_and_not_by_grass(rig):
    r = rig()
    roi = r.points.get("title.start")
    frame = np.full((1080, 1920, 3), 40, np.uint8)
    assert r.detector.find_start(frame) is None
    left, top, right, bottom = roi.pixels((1920, 1080))
    frame[top + 20:bottom - 20, left + 100:right - 100] = looks.PLAY_GREEN
    assert r.detector.find_start(frame) == roi.centre
    frame[600:, :700] = looks.PLAY_GREEN
    assert r.detector.find_start(frame) is None


def test_reel_zone_width():
    bar = np.full((21, 405, 3), 30, np.uint8)
    bar[:, 186:286] = (200, 80, 160)
    colour = looks.zone_colour(bar)
    assert colour == (200, 80, 160)
    assert looks.zone_width(bar, colour) == 100
    bar[:, 200:286] = (120, 200, 90)
    assert looks.zone_width(bar, colour) == 14
    assert looks.zone_width(np.full_like(bar, 30), colour) == 0


def test_dialogue_choices_by_colour():
    row = np.full((50, 884, 3), 20, np.uint8)
    cv2.putText(row, "Open Shop", (60, 34), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (60, 220, 90), 2)
    cv2.putText(row, "Leave", (700, 34), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (230, 60, 60), 2)
    g, red = looks.choice(row, "green"), looks.choice(row, "red")
    assert 0.05 < g[0] < 0.25 and 0.75 < red[0] < 0.9
    assert looks.choice(np.full((50, 884, 3), (60, 200, 60), np.uint8), "green") is None       # grass


# ------------------------------------------------------------------------------------------------ Roblox's log
def rpc(biome=None, state=None):
    data = {}
    if biome:
        data["largeImage"] = {"hoverText": biome, "assetId": 1}
    if state:
        data["state"] = state
    return ("2026-12-28T10:00:00.000Z,1.0,abc,6 [FLog::Output] [BloxstrapRPC] "
            + json.dumps({"command": "SetRichPresence", "data": data}) + " trailing")


def test_log_lines():
    assert parse(rpc("SAND STORM", 'Equipped "Common"')) == [{"kind": "biome", "name": "SAND STORM"},
                                                            {"kind": "aura", "name": "Common"}]
    assert parse(rpc("(Event) Graveyard"))[0]["name"] == "GRAVEYARD"
    assert parse(rpc(state="In Main Menu")) == [{"kind": "menu", "on": True}]
    assert parse("x [FLog::Network] Client has been disconnected with reason: 277")[0]["why"] == "277"
    assert parse("x [FLog::CreatorOutput] Lost connection with reason joke")[:1] == []
    assert parse("[BloxstrapRPC] {not json") == [] and parse("nothing") == []


def write(path, *lines, mode="a"):
    with open(path, mode, encoding="utf-8") as f:
        f.writelines(line + "\n" for line in lines)


def test_tail_reads_news_and_survives_a_new_client(tmp_path):
    a = tmp_path / "0.1_Player_AAA_last.log"
    write(a, "Connection accepted from 1.2.3.4", rpc("WINDY"), rpc("SNOWY"))
    tail = LogTail([tmp_path])
    first = tail.poll()
    assert [(e["name"], e["old"]) for e in first] == [("SNOWY", True)]        # history: only what still holds
    assert tail.connection == "joined" and tail.poll() == []
    with open(a, "a", encoding="utf-8") as f:                                 # half a line is not a line
        f.write(rpc("HELL")[:60])
    assert tail.poll() == []
    with open(a, "a", encoding="utf-8") as f:
        f.write(rpc("HELL")[60:] + "\n")
    assert [e["name"] for e in tail.poll()] == ["HELL"]

    b = tmp_path / "0.2_Player_BBB_last.log"                                  # a launcher's log that joins nothing
    write(b, "starting")
    os.utime(b, (time.time() + 5, time.time() + 5))
    tail.poll()
    assert tail.path == a
    write(a, "Client has been disconnected with reason: 277")
    tail.poll()
    assert tail.connection == "lost"
    write(b, "Connection accepted from 1.2.3.4", rpc("RAINY"))
    assert [e["name"] for e in tail.poll() if e["kind"] == "biome"] == ["RAINY"]
    assert tail.path == b and tail.connection == "joined"
    write(a, rpc("NULL"))                                                     # the old client's last words
    assert tail.poll() == [] and tail.path == b


def test_a_log_from_hours_ago_says_nothing(tmp_path):
    a = tmp_path / "0.1_Player_AAA_last.log"
    write(a, "Connection accepted from 1.2.3.4", rpc("GLITCHED"))
    os.utime(a, (time.time() - 7200,) * 2)
    tail = LogTail([tmp_path])
    assert tail.poll() == [] and tail.connection == ""


# ------------------------------------------------------------------------------------------------ text
def test_look_alike_letters_and_numerals():
    assert is_name("Heovenly Potion", "Heavenly Potion")
    assert is_name("Fortune Potion lI", "Fortune Potion II")
    assert not is_name("Fortune Potion I", "Fortune Potion II")
    assert not is_name("One-time Biome Randomizer", "Biome Randomizer")
    names = ["Fortune Potion I", "Fortune Potion II", "Fortune Potion III", "Lucky Potion", "Lucky Potion L"]
    assert closest("Fortune Potion lll", names) == "Fortune Potion III"
    assert closest("Fortune Potlon l", names) == "Fortune Potion I"
    assert closest("Lucky Potion L", names) == "Lucky Potion L"
    assert closest("Speed boots", names) is None
    assert has("Not enoogh ingredients", "not enough") and not has("hat", "shop")
    assert number("12.3k") == 12300 and number("1,250") == 1250 and number("342,4433") is None


def test_merchant_chat_lines():
    assert merchant_in("[Merchant]: Mari has arrived on the island...") == "Mari"
    assert merchant_in("[Merchant]: Jesterhasarived") == "Jester"
    assert merchant_in("ferrari arrived") is None and merchant_in("Mari left") is None


def test_merchant_cache_is_opened_read_only(tmp_path):
    import sqlite3

    from foumacro.vision.merchantcache import KNOWN, MerchantCache
    db = tmp_path / "rbx-storage.db"
    con = sqlite3.connect(db)
    con.execute("CREATE TABLE files (id BLOB, content BLOB, atime INTEGER, category INTEGER)")
    mari = next(k for k, v in KNOWN.items() if v == "Mari")
    con.execute("INSERT INTO files VALUES (?, ?, ?, 11)", (b"1", f"https://x/v2/sc7/{mari}?".encode(), 2000))
    con.commit()
    con.close()
    before = db.read_bytes()
    c = MerchantCache(db, since_ms=1000)
    assert c.poll() == ["Mari"] and c.poll() == []
    assert db.read_bytes() == before
    assert MerchantCache(tmp_path / "none.db", 0).poll() == [] and not (tmp_path / "none.db").exists()


def test_crop_matches_window_box(rig):
    w = rig().windows.window
    roi = Roi(0.25, 0.5, 0.1, 0.1)
    left, top, right, bottom = w.box(roi)
    img = np.zeros((1080, 1920, 3), np.uint8)
    assert crop(img, roi).shape[:2] == (bottom - top, right - left)


def test_pieces_of_one_row_stay_in_order():
    """From a real screen: the button read as 'ON Auto roll:' because ON sat two pixels higher."""
    got = reading_order([Line("ON", 110, 17), Line("Auto roll:", 50, 19), Line("below", 40, 45), Line("top", 90, 2)], [16, 16, 16, 12])
    assert [q.text for q in got] == ["top", "Auto roll:", "ON", "below"]


def test_the_running_games_log_wins_although_the_listing_calls_it_older(tmp_path, monkeypatch):
    """From a real PC: Windows shows an open file's date as it was when it was opened, so the previous game's log, closed a
    minute after this one started, looked newer."""
    import os
    import time

    from foumacro.vision import robloxlog
    line = '2026Z,1,1,6,Info [FLog::CreatorOutput] [BloxstrapRPC] {"command":"SetRichPresence","data":{"largeImage":{"hoverText":"%s"}}}\n'
    old, new = (tmp_path / f"0.751.0.1_20261228T{t}Z_Player_{n}_last.log" for t, n in (("104512", "FDFA1"), ("130140", "19C11")))
    old.write_text("Connection accepted from x\n" + line % "WINDY")
    new.write_text("Connection accepted from x\n" + line % "SNOWY")
    now = time.time()
    os.utime(old, (now - 3000, now - 3000))
    os.utime(new, (now - 3060, now - 3060))                     # what the listing says
    real = robloxlog.real_times
    monkeypatch.setattr(robloxlog, "real_times", lambda p: (now, real(p)[1]) if "19C11" in str(p) else real(p))
    tail = robloxlog.LogTail([tmp_path])
    assert [e["name"] for e in tail.poll()] == ["SNOWY"] and tail.connection == "joined"
