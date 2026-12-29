import pytest

from foumacro.core.state import State
from foumacro.input.windows import Window
from foumacro.reconnect.links import BadLink, parse

from .fakes import LINK, Script

GREEN = (0x7E, 0xFF, 0x91)


class Roblox:
    """What the client does after the link opens: window, title screen with Start, then the game."""

    def __init__(self, r, window_after=5, title_after=20, takes_clicks=1, fullscreen=True):
        self.r, self.at, self.clicks, self.takes = r, None, 0, takes_clicks
        self.window_after, self.title_after, self.fullscreen = window_after, title_after, fullscreen
        r.system.on_open = self.launch
        r.clock.on_sleep = self.tick
        self.start = r.points.get("title.start")

    def launch(self):
        self.at, self.clicks = self.r.clock.now(), 0
        self.r.system.running = True

    def tick(self, now):
        r = self.r
        if self.at is None or not r.system.running:
            return
        if now - self.at >= self.window_after and r.windows.window is None:
            r.windows.window = Window(88, 8, "Roblox", (100, 80, 1280, 720) if not self.fullscreen else (0, 0, 1920, 1080),
                                      borderless=self.fullscreen)
            r.windows.front = 1
        if r.windows.window is None:
            return
        presses = sum(1 for s in r.backend.sent if s == ("mouse", "left", "down"))
        if now - self.at >= self.title_after and presses < self.takes:
            left, top, right, bottom = self.start.pixels((1920, 1080))
            r.frames.image[top + 20:bottom - 20, left + 100:right - 100] = GREEN
            r.tail.connection, r.tail.in_menu = "joined", True
        elif presses >= self.takes:
            r.frames.image[:] = 90
            r.tail.connection, r.tail.in_menu, r.tail.aura = "joined", False, "Common"
        if not r.windows.window.borderless and ("key", "f11", "down") in r.backend.sent:
            r.windows.window = Window(88, 8, "Roblox", (0, 0, 1920, 1080), borderless=True)


def drop(r, why="lost"):
    r.tail.connection, r.tail.why = "lost", "277"
    r.engine.monitor_tick()


def test_disconnect_to_back_in_game(rig):
    job = Script(body=lambda ctx: ctx.sleep(1), every=5)
    r = rig(job).start()
    r.run()
    Roblox(r)
    drop(r)
    r.run()
    steps = [d["step"] for d in r.kinds("reconnect")]
    assert steps == ["release", "grace", "close", "launch", "window", "front", "fullscreen", "load", "start", "hud", "done"]
    assert r.system.opened == [LINK] and r.system.closed == 1
    assert r.engine.state is State.RUNNING and r.engine.world.place == "spawn"
    assert r.left_down() == []
    assert [d["what"] for d in r.kinds("connection")] == ["lost", "back"]
    before = job.runs
    r.clock.advance(10)
    r.run(2)
    assert job.runs > before                        # the queue carries on


def test_disconnect_mid_step_requeues_that_step_once(rig):
    job = Script(body=lambda ctx: (ctx.guard.down(ctx.token, "w"), ctx.sleep(3)))
    r = rig(job).start()
    r.clock.on_sleep = lambda t: drop(r) if job.runs == 1 else None
    r.run()
    assert [t.key for t in r.engine.queue.waiting()] == ["job"]
    assert r.left_down() == []
    Roblox(r)
    r.run(2)
    assert job.runs == 2


def test_windowed_client_is_sent_fullscreen(rig):
    r = rig().start()
    Roblox(r, fullscreen=False)
    drop(r)
    r.run()
    assert ("f11", "down") in r.sent()
    assert r.windows.window.size == (1920, 1080) and r.windows.window.borderless


def test_other_monitor_size_is_logged_not_fatal(rig):
    r = rig().start()
    r.windows.monitor = (2560, 1440)
    Roblox(r)
    drop(r)
    r.run()
    assert r.engine.state is State.RUNNING
    assert r.sent().count(("f11", "down")) == 2     # tried, then carried on


def test_self_rejoin_inside_the_grace_period(rig):
    r = rig().start()
    drop(r)

    def back(t):
        r.tail.connection, r.tail.why = "joined", ""
    r.clock.on_sleep = back
    r.run()
    assert r.system.opened == [] and r.engine.state is State.RUNNING


def test_title_screen_only_needs_start(rig):
    r = rig().start()
    r.cfg.set("server.link", "")                    # works without a link: nothing has to be reopened
    game = Roblox(r, title_after=0)
    game.launch()
    game.tick(r.clock.now())
    r.engine.monitor_tick()
    r.engine.monitor_tick()
    r.run()
    assert r.sent("mouse") == [("left", "down"), ("left", "up")]
    assert r.system.opened == [] and r.system.closed == 0
    assert r.engine.state is State.RUNNING and r.kinds("connection") == []


def test_both_files_agree_on_the_title_reason():
    from foumacro.core import engine
    from foumacro.reconnect import manager
    assert engine.TITLE == manager.TITLE


def test_crash_is_noticed_and_rejoined(rig):
    r = rig().start()
    r.engine.monitor_tick()
    r.system.running, r.windows.window = False, None
    r.engine.monitor_tick()
    assert r.engine.state is State.RUNNING          # one missing look is only a redraw
    r.clock.advance(15)
    r.engine.monitor_tick()
    Roblox(r)
    r.run()
    assert len(r.system.opened) == 1 and r.system.closed == 0


def test_gives_up_after_the_last_attempt(rig):
    r = rig().start()
    r.cfg.set("server.max_attempts", 2)
    r.system.on_open = lambda: None                 # the link does nothing
    drop(r)
    r.run()
    assert len(r.system.opened) == 2
    assert r.engine.state is State.IDLE and "Could not get back in" in r.engine.machine.why
    assert [d["what"] for d in r.kinds("connection")] == ["lost", "failed"]


def test_kill_during_a_rejoin(rig):
    r = rig().start()
    game = Roblox(r)
    drop(r)

    def kill(t):
        game.tick(t)
        if r.system.opened:
            r.engine.kill()
    r.clock.on_sleep = kill
    r.run()
    assert r.engine.state is State.KILLED and r.left_down() == []
    r.run(3)
    assert len(r.system.opened) == 1


def test_auto_reconnect_off_pauses_with_the_reason(rig):
    r = rig().start()
    r.cfg.set("server.auto_reconnect", False)
    drop(r)
    assert r.engine.state is State.PAUSED
    assert "turned off" in r.engine.machine.why


def test_direct_method_and_test_launch(rig):
    r = rig()
    r.cfg.set("server.method", "direct")
    r.engine._spawn_worker = lambda: None
    Roblox(r)
    r.engine.test_reconnect()
    r.run()
    assert r.system.opened[0].startswith("roblox://navigation/share_links?code=")
    assert r.engine.state is State.IDLE and "worked" in r.engine.machine.why


def test_start_that_never_takes_is_a_clear_error(rig):
    r = rig().start()
    r.cfg.set("server.max_attempts", 1)
    Roblox(r, takes_clicks=99)
    drop(r)
    r.run()
    assert "Take its picture again" in r.engine.machine.why


CODE = "0123456789abcdef0123456789abcdef"


@pytest.mark.parametrize("text, web", [
    (LINK, LINK),
    (f"  join me: https://www.roblox.com/share?type=Server&code={CODE.upper()}Roblox thanks", LINK),
    (f"https://www.roblox.com/share-links?code={CODE}&type=Server", LINK),
    ("https://www.roblox.com/games/15532962292/Sols-RNG?privateServerLinkCode=12345678901234567890&x=1",
     "https://www.roblox.com/games/15532962292?privateServerLinkCode=12345678901234567890"),
    ("https://www.roblox.com/id/games/15532962292/x?privateServerLinkCode=12345678901234567890",
     "https://www.roblox.com/games/15532962292?privateServerLinkCode=12345678901234567890"),
])
def test_links_that_work(text, web):
    assert parse(text).web == web


@pytest.mark.parametrize("text, say", [
    ("", "full link"),
    ("https://roblox.com.evil.example/share?code=" + CODE + "&type=Server", "not a roblox.com"),
    ("http://www.roblox.com/share?code=" + CODE + "&type=Server", "not a roblox.com"),
    ("https://www.roblox.com/games/15532962292/Sols-RNG", "public game page"),
    ("https://www.roblox.com/share?code=abc&type=Server", "cut short"),
    ("https://www.roblox.com/share?code=" + CODE + "&type=ExperienceInvite", "not for a private server"),
    ("https://www.roblox.com/home", "not a private server"),
])
def test_links_that_do_not(text, say):
    with pytest.raises(BadLink, match=say):
        parse(text)


def test_a_browser_that_waits_for_an_answer_is_passed_by(rig):
    r = rig().start()
    game = Roblox(r)
    launch = game.launch
    r.system.starting = lambda: r.system.running
    r.system.on_open = lambda: launch() if r.system.opened[-1].startswith("roblox:") else None
    drop(r)
    r.run()
    assert r.system.opened == [LINK, parse(LINK).app] and r.engine.state is State.RUNNING
    assert r.reconnector.app_opens                                      # it has worked, so from now on that comes first


def test_a_window_that_falls_back_is_made_full_again(rig):
    r = rig().start()
    game = Roblox(r)
    tick, fell = game.tick, []

    def falls(now):
        tick(now)
        if r.windows.window is not None and game.at is not None and now - game.at > 12 and not fell:
            fell.append(now)
            r.tail.connection, r.tail.in_menu = "joined", True
            r.windows.window = Window(88, 8, "Roblox", (0, 30, 1920, 1050), borderless=False)
            r.backend.sent.clear()
    r.clock.on_sleep = falls
    drop(r)
    r.run()
    assert fell and r.windows.window.borderless and r.engine.state is State.RUNNING

