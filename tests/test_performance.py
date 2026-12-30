"""The promises about staying light: look at little, look less, and never read the same thing twice."""
import numpy as np
import pytest

from foumacro.core import performance
from foumacro.vision.capture import View, crop
from foumacro.vision.looks import small_grey
from foumacro.vision.ocr import Line
from foumacro.vision.robloxlog import LogTail

from .fakes import MONITOR, Rig


class Counting:
    """Counts the pixels that are copied off the screen."""

    def __init__(self, frames):
        self.frames, self.pixels = frames, 0

    def grab(self, box):
        self.pixels += (box[2] - box[0]) * (box[3] - box[1])
        return self.frames.grab(box)

    def client(self, w):
        self.pixels += w.size[0] * w.size[1]
        return self.frames.client(w)


@pytest.fixture
def rig(tmp_path):
    r = Rig(tmp_path)
    r.detector.frames = Counting(r.frames)
    return r


def test_a_view_shows_the_same_as_a_whole_picture(rig):
    rig.frames.image[:] = np.random.default_rng(0).integers(0, 255, rig.frames.image.shape, np.uint8)
    view = View(rig.frames, rig.windows.find())
    for key in ("title.start", "chat.area", "fishing.button"):
        roi = rig.points.get(key)
        assert np.array_equal(crop(view, roi), crop(rig.frames.image, roi))
    assert view.shape == rig.frames.image.shape


def test_nothing_is_copied_while_roblox_is_covered(rig):
    rig.windows.front = 1
    snap = rig.detector.scan(running=True)
    assert rig.detector.frames.pixels == 0 and snap.screen == "in_game" and snap.small is None


def test_before_start_only_small_parts_are_looked_at(rig):
    rig.detector.scan(running=False)
    assert 0 < rig.detector.frames.pixels < 0.1 * MONITOR[0] * MONITOR[1]


def test_the_chat_is_read_once_until_a_line_is_added(rig):
    reads = []
    rig.ocr._installed = True
    rig.ocr.read = lambda img, scale=1.0, quick=False: reads.append(len(img)) or [Line("Mari has arrived", 0, 0)]
    left, top, right, _ = rig.points.get("chat.area").pixels(MONITOR)
    line = lambda n: rig.frames.image.__setitem__((slice(top + 30 * n, top + 30 * n + 8), slice(left + 5, right - 5)), 255)
    line(1)

    def looks(n):
        out = []
        for _ in range(n):
            rig.clock.advance(6)
            out += rig.detector.scan(running=True).events
        return out
    assert [e["name"] for e in looks(4)] == ["Mari"] and len(reads) == 1
    line(2)
    looks(2)
    assert len(reads) == 2 and reads[1] < reads[0]         # only what is new
    rig.clock.advance(60)                   # and once in a while anyway
    looks(1)
    assert len(reads) == 3 and reads[2] == reads[0]        # and then all of it


def test_modes_and_a_wrong_one(rig):
    gaps = [performance.MODES[m].scan_s for m in ("light", "balanced", "quick")]
    assert gaps == sorted(gaps, reverse=True)
    rig.cfg.set("performance.mode", "nonsense")
    assert performance.mode(rig.cfg).key == "balanced"


def test_the_reader_gives_its_memory_back(rig, monkeypatch):
    from foumacro.vision import ocr
    now = [1000.0]
    monkeypatch.setattr(ocr.time, "monotonic", lambda: now[0])
    rig.ocr._engine, rig.ocr._used_at = object(), 1000.0
    rig.ocr.rest()
    assert rig.ocr.loaded
    now[0] += performance.mode(rig.cfg).idle_free_s + 1
    rig.ocr.rest()
    assert not rig.ocr.loaded


def test_the_small_picture_still_notices_change():
    a = np.full((1080, 1920, 3), 60, np.uint8)
    b = a.copy()
    b[500:700, 800:1200] = 120
    x, y = small_grey(a), small_grey(b)
    assert x.shape == (54, 96) and np.abs(x.astype(int) - y.astype(int)).mean() > 0.6


def test_in_a_game_the_log_folder_is_not_searched_every_time(tmp_path):
    (tmp_path / "1_Player_a_last.log").write_text("Connection accepted from 1.2.3.4\n")
    tail, n = LogTail([tmp_path]), []
    pick = tail._pick
    tail._pick = lambda: n.append(1) or pick()
    for _ in range(5):
        tail.poll()
    assert tail.connection == "joined" and len(n) == 1


def test_usage_reads_sensibly():
    u = performance.Usage()
    u._at -= 5
    u.look()
    assert 0 <= u.cpu <= 100 and u.memory_mb > 10 and "MB" in u.text


def test_only_the_new_lines_of_the_chat_are_read():
    from foumacro.vision.detector import new_from
    rng = np.random.default_rng(3)
    lines = [rng.random((18, 300)) < 0.3 for _ in range(9)]

    def chat(which, high=200, step=30):
        out = np.zeros((high, 300), bool)
        for i, n in enumerate(which):
            out[8 + i * step:26 + i * step] = lines[n]
        return out
    full = chat([0, 1, 2, 3, 4, 5])
    assert new_from(chat([0, 1]), chat([0, 1, 2])) == 8 + 30 + 18              # there was room under them
    assert new_from(full, chat([1, 2, 3, 4, 5, 6])) == 176 - 30                # one line pushed the rest up
    assert new_from(full, chat([2, 3, 4, 5, 6, 7])) == 176 - 60
    assert new_from(full, chat([8, 7, 6, 8, 7, 6])) == 0                       # something else entirely: read it all


def test_a_small_pc_is_told_about_eco(monkeypatch):
    from types import SimpleNamespace

    import psutil
    monkeypatch.setattr(psutil, "virtual_memory", lambda: SimpleNamespace(total=int(7.9 * 2**30)))
    assert "8 GB" in performance.small_pc()
    monkeypatch.setattr(psutil, "virtual_memory", lambda: SimpleNamespace(total=32 * 2**30))
    monkeypatch.setattr(psutil, "cpu_count", lambda logical=True: 8)
    assert performance.small_pc() == ""
    performance.give_back()
