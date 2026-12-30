"""Walks played on a small map. The camera is squared: W is west, S east, A south, D north, and Jake's shop is south-east.

The game drops a key pressed while one of its windows is still closing, and Roblox can miss the Esc of a reset. Both used to
send the whole walk somewhere else without anybody noticing."""
import cv2
import numpy as np
import pytest

from foumacro.routines import game
from foumacro.routines.game import Game

from .fakes import Script

STAND, JAKE = (-5.0, -2.45), (3.0, -2.0)
SCENE = cv2.resize(np.random.default_rng(7).integers(40, 215, (60, 110, 3), np.uint8), (4400, 2400))


class World:
    """Spawn at 0, 0 with walls around the map. One unit is one second of walking with VIP."""

    def __init__(self, r, deaf_s=0.0, miss_esc=0, turning_s=0.0, speed=1.0, at=(0.0, 0.0)):
        self.r, self.deaf_s, self.miss_esc, self.turning_s, self.speed = r, deaf_s, miss_esc, turning_s, speed
        self.x, self.y = at
        self.held, self.seen, self.last = set(), 0, r.clock.now()
        self.menu, self.collection, self.shut_at, self.typed = False, False, -99.0, []
        self.resets = 0
        r.clock.on_sleep = self.tick
        self.paint(r.clock.now())

    def inside(self, key, pos):
        left, top, right, bottom = self.r.points.get(key).pixels((1920, 1080))
        return left <= pos[0] <= right and top <= pos[1] <= bottom

    def tick(self, now):
        dt, self.last = now - self.last, now
        for k in self.held:
            dx, dy = {"w": (-1, 0), "s": (1, 0), "a": (0, -1), "d": (0, 1)}.get(k, (0, 0))
            self.x = min(6.0, max(-5.0, self.x + dx * dt * self.speed))
            self.y = min(6.0, max(-5.0, self.y + dy * dt * self.speed))
        sent = self.r.backend.sent
        new, self.seen = sent[self.seen:], len(sent)
        for s in new:
            if s[0] == "move":
                self.mouse = s[1:3]
            elif s == ("mouse", "left", "down"):
                if self.inside("side.collection", self.mouse):
                    self.collection = True
                elif self.collection and self.inside("collection.exit", self.mouse):
                    self.collection, self.shut_at = False, now
            elif s[0] == "key" and s[2] == "down":
                self.key(s[1], now)
            elif s[0] == "key":
                self.held.discard(s[1])
        self.paint(now)

    def key(self, k, now):
        if k == "esc":
            if self.miss_esc:
                self.miss_esc -= 1
            else:
                self.menu, self.typed = not self.menu, []
        elif self.menu:
            self.typed.append(k)
            if self.typed[-2:] == ["r", "enter"]:
                self.menu, self.x, self.y, self.resets = False, 0.0, 0.0, self.resets + 1
        elif not self.collection and now - self.shut_at >= self.deaf_s:
            self.held.add(k)

    def paint(self, now):
        ox, oy = int(1200 + self.x * 120), int(660 - self.y * 90)
        if now - self.shut_at < self.turning_s:
            ox += int(400 * (self.turning_s - (now - self.shut_at)))
        img = SCENE[oy:oy + 1080, ox:ox + 1920].copy()
        if self.menu:
            img = (img * 0.3).astype(np.uint8)
        if self.collection:
            left, top, right, bottom = self.r.points.get("collection.list").pixels((1920, 1080))
            img[top:bottom, left:right] = 60
            for y in range(top + 20, bottom - 5, 60):
                img[y:y + 2, left:right] = 200
        self.r.frames.image = img

    def off(self, spot):
        return ((self.x - spot[0]) ** 2 + (self.y - spot[1]) ** 2) ** 0.5


def trip(rig, name="memory", vip=True, place="unknown", **world):
    r = rig(Script(body=lambda ctx: (setattr(ctx.world, "place", place), Game(ctx).go(name, vip=vip))))
    w = World(r, **world)
    r.start()
    r.run()
    assert r.left_down() == []
    return w


def test_the_walk_to_memory_match_ends_at_the_stand(rig):
    w = trip(rig)
    assert w.off(STAND) < 0.15 and w.resets == 1


@pytest.mark.parametrize("deaf_s", [0.6, 1.0, 1.6])
def test_a_first_key_the_game_drops_is_pressed_again(rig, deaf_s):
    """Without its W the walk went straight south from spawn and ended on Jake's side of the map."""
    w = trip(rig, deaf_s=deaf_s)
    assert w.off(STAND) < 0.2, (w.x, w.y)


def test_that_is_what_used_to_go_wrong(rig, monkeypatch):
    monkeypatch.setattr(game.Game, "first_keys", staticmethod(lambda events: []))
    monkeypatch.setattr(game.Game, "settle", lambda self, most=2.5: True)
    w = trip(rig, deaf_s=1.6)
    assert w.off(STAND) > 2 and w.x > -3


def test_a_reset_that_did_not_take_is_done_again(rig):
    """The walk used to start from wherever the character stood."""
    w = trip(rig, miss_esc=1, at=(3.0, 2.0))
    assert w.resets == 1 and w.off(STAND) < 0.15


def test_it_waits_until_the_camera_has_stopped_turning(rig):
    w = trip(rig, turning_s=1.2)
    assert w.off(STAND) < 0.2


def test_right_after_joining_there_is_no_reset(rig):
    w = trip(rig, place="spawn")
    assert w.resets == 0 and w.off(STAND) < 0.15


@pytest.mark.parametrize("vip, speed", [(True, 0.8), (False, 1.0), (True, 0.93), (True, 1.07)])
def test_a_small_miss_or_the_wrong_vip_setting_is_felt_out(rig, vip, speed):
    """VIP walks 1.25 times as fast. With the wrong setting only the last stretch along the wall comes out wrong."""
    found = []

    def body(ctx):
        g = Game(ctx)
        g.go("memory", vip=vip)
        there = lambda: w.off(STAND) < 0.22
        found.append(there() or g.feel_for(there))
    r = rig(Script(body=body))
    w = World(r, speed=speed)
    r.start()
    r.run()
    assert found == [True], (w.x, w.y)


def test_in_the_dark_it_goes_by_time_as_before(rig):
    r = rig(Script(body=lambda ctx: Game(ctx).go("memory", vip=True)))
    World(r)
    r.clock.on_sleep = None
    r.frames.image[:] = 4
    r.start()
    r.run()
    assert [k for k, how in r.sent() if how == "down"][:3] == ["esc", "r", "enter"]


def test_the_way_from_flarg_to_the_water_survives_his_talk_closing(rig):
    """On the test PC every second trip from Flarg missed the water: the first key came right after his talk was closed."""
    end = {}

    def body(ctx):
        g = Game(ctx)
        w.shut_at = ctx.clock.now()                     # his talk has just been closed
        g.walk(game.route(ctx.cfg, "fishing_spot", True))
        end["at"] = (round(w.x, 1), round(w.y, 1))
    r = rig(Script(body=body))
    w = World(r, deaf_s=1.0)
    r.start()
    r.run()
    assert end["at"] == (-2.3, -3.0)
