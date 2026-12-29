import cv2
import numpy as np

from foumacro.core.awake import Awake
from foumacro.vision import looks
from foumacro.vision.capture import crop
from foumacro.vision.roi import Roi


def title(size=(1920, 1080), colour=(95, 125, 255), at=(0.05, 0.945), text="Play", scale=1.5):
    w, h = size
    img = np.full((h, w, 3), 30, np.uint8)
    cv2.putText(img, text, (int(at[0] * w), int(at[1] * h)), cv2.FONT_HERSHEY_SIMPLEX, scale * h / 1080, colour, max(2, round(5 * h / 1080)), cv2.LINE_8)
    return img


def spot(img):
    h, w = img.shape[:2]
    return looks.play_word(crop(img, Roi(*looks.PLAY_WORD)), w, h)


def test_the_blue_play_lettering_is_found_at_any_size():
    for size in ((1920, 1080), (1366, 768), (2560, 1440)):
        x, y = spot(title(size))
        assert 0.05 < x < 0.11 and 0.91 < y < 0.95, size


def test_a_night_light_does_not_hide_it():
    assert spot(title(colour=(75, 108, 244))) is not None           # as it arrives on a PC with one


def test_other_blue_things_are_not_play():
    assert spot(np.full((1080, 1920, 3), 30, np.uint8)) is None
    assert spot(np.full((1080, 1920, 3), (95, 125, 255), np.uint8)) is None         # a blue wall
    assert spot(title(colour=(20, 60, 255))) is None and spot(title(at=(0.5, 0.945))) is None and spot(title(text="Playground")) is None


def test_it_only_counts_on_the_title_screen(rig):
    r = rig().start()
    r.frames.image[:] = title()
    r.tail.aura, r.tail.in_menu = "Common", False
    assert r.detector.scan().start_at is None
    r.tail.in_menu = True
    assert r.detector.scan().start_at is not None


def test_the_pc_stays_awake_only_while_it_runs(rig):
    r, asked = rig(), []
    Awake(r.cfg, r.bus, r.engine, asked.append)
    r.engine.monitor_tick()
    r.start()
    r.engine.monitor_tick()
    r.engine.monitor_tick()
    r.engine.pause()
    r.engine.monitor_tick()
    r.engine.resume()
    r.engine.monitor_tick()
    r.cfg.set("input.keep_awake", False)
    r.engine.monitor_tick()
    assert asked == [True, False, True, False]


def test_a_start_that_only_passes_the_link_on_does_not_hide_the_join(tmp_path):
    from foumacro.vision.robloxlog import LogTail
    game = tmp_path / "0.1_20260101T100000Z_Player_AAAA_last.log"
    game.write_text("! Joining game 'a'\nConnection accepted from 1\n" + "x" * 9000 + "\n")
    t = LogTail([tmp_path])
    t.poll()
    assert t.connection == "joined"
    before = t.joins
    t.forget()
    short = tmp_path / "0.1_20260101T100100Z_Player_BBBB_last.log"
    short.write_text("starting\n")                          # not yet clear what it is
    t.poll()
    short.write_text("starting\nNoReload Detector: Deeplinking NoReload!\n")
    t.poll()
    with open(game, "a") as f:
        f.write("! Joining game 'b'\nConnection accepted from 2\n")
    t.poll()
    t.poll()
    assert t.path == game and t.connection == "joined" and t.joins == before + 1
