"""The window, drawn off screen."""
import json
import os

import numpy as np
import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6")

from PySide6.QtCore import QPoint, Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402

from foumacro.app import App  # noqa: E402
from foumacro.core import performance  # noqa: E402
from foumacro.core.state import State  # noqa: E402
from foumacro.core.tasks import Task  # noqa: E402
from foumacro.ui.jobs import BY_KEY, JOBS, timer_text  # noqa: E402
from foumacro.ui.main_window import PLACES, MainWindow, make_qt  # noqa: E402
from foumacro.ui.status import checks, forget_missing, headline, job_status  # noqa: E402
from foumacro.ui.widgets import Row  # noqa: E402
from foumacro.ui.wizard import STEPS, Wizard  # noqa: E402

from .fakes import LINK, FakeWindows  # noqa: E402


@pytest.fixture
def win(tmp_path):
    qt = make_qt()
    app = App(tmp_path / "home")
    w = MainWindow(app)
    w.show()
    qt.processEvents()
    yield w
    w.close()
    w.deleteLater()
    qt.sendPostedEvents(None, 52)              # really delete it, or every later restyle has to visit it too
    qt.processEvents()


def routes(win):
    return [f"{k}/{t}" if t else k for k, p in win.pages.items() for t in getattr(p, "tabs", [""])]


def test_every_page_and_tab_opens(win):
    assert list(PLACES) == list(win.pages) == list(win.nav) and len(PLACES) == 6
    for route in routes(win):
        win.go(route)
        assert win.route == route and win.stack.currentWidget() is win.pages[route.partition("/")[0]]
        assert win.shown.isVisibleTo(win) and win.nav[route.partition("/")[0]].isChecked()


def test_tabs_are_only_made_when_opened_and_remembered(win):
    farm = win.pages["farm"]
    assert not farm.made
    win.go("farm/crafting")
    assert win.route == "farm/crafting" and list(farm.made) == ["crafting"]
    win.go("profiles/keys")
    win.go("overview")
    win.go("profiles")
    assert win.route == "profiles/keys"


def test_the_job_list_has_every_job_once_with_its_switch(win):
    win.go("farm")
    farm = win.pages["farm"]
    assert set(farm.rows) == {j.key for j in JOBS}
    for j in JOBS:
        row = farm.rows[j.key]
        row.click()
        assert win.route == j.route and [r for r in farm.rows.values() if r.isChecked()] == [row] and win.nav["farm"].isChecked()
        if j.switch:
            before = win.app.cfg.get(j.switch)
            row.box.click()
            assert win.app.cfg.get(j.switch) is not before and win.shown.big.isChecked() is not before
    farm.off.click()
    assert not any(win.app.cfg.get(j.switch) for j in JOBS if j.switch)


def test_the_job_filter(win):
    win.go("farm")
    farm = win.pages["farm"]
    farm.find.setText("cauldron")
    assert [k for k, r in farm.rows.items() if not r.isHidden()] == ["crafting"]
    farm.find.setText("no such thing")
    assert not farm.none.isHidden()
    farm.find.clear()
    assert all(not r.isHidden() for r in farm.rows.values()) and farm.none.isHidden()


@pytest.mark.parametrize("typed, route", [("cooldown", "farm/sc_br"), ("vip pass", "farm/fishing"), ("webhook url", "reports/discord"), ("eco", "diagnostics/performance"),
                                          ("hotkey", "profiles/keys"), ("failsafe", "diagnostics/health"), ("cursor", "profiles/general"),
                                          ("private server link", "profiles/server")])
def test_search_finds_settings_by_what_people_call_them(win, typed, route):
    assert route in [e.route for e in win.search.hits(typed)], [(e.title, e.route) for e in win.search.hits(typed)]


def test_search_opens_the_page_and_lights_the_line(win):
    win.search.setText("give up after")
    assert win.search.panel.isVisible()
    QTest.keyClick(win.search, Qt.Key.Key_Return)
    assert win.route == "profiles/server" and win.search.text() == "" and not win.search.panel.isVisible()
    lit = [w for w in win.shown.findChildren(Row) if w.property("found")]
    assert [w.title.text() for w in lit] == ["Give up after"]
    win.search.setText("qqqq")
    assert win.search.hits("qqqq") == [] and win.search.list.count() == 1
    QTest.keyClick(win.search, Qt.Key.Key_Escape)
    assert not win.search.panel.isVisible()


def test_home_tells_what_just_happened(win):
    home = win.pages["overview"]
    assert home.news_section.isHidden()
    win.app.bus.emit("item", name="Strange Controller", outcome="used", how="Normal became Hell")
    win.app.bus.emit("connection", what="back", why="")
    win.app.bus.emit("biome", name="WINDY", running=False)
    win.refresh()
    assert [t for _, t in win.news.rows] == ["Back in your server", "Strange Controller: Normal became Hell"]
    assert not home.news_section.isHidden()
    win.rebuild()                                   # a new page, the same news, and no second listener
    win.app.bus.emit("crafted", item="Warp Potion")
    win.refresh()
    assert [t for _, t in win.news.rows][:2] == ["Crafted Warp Potion", "Back in your server"]


def test_the_credits_name_everyone_with_a_picture(win):
    from PySide6.QtWidgets import QLabel

    from foumacro.ui.pages.credits import CHANNEL, Portrait
    win.go("credits")
    words = " ".join(w.text() for w in win.shown.findChildren(QLabel))
    for name in ("Founel", "raendakyato", "Prae", "yuzuteio", "AnemoSkye", "anemoskye", "Yukina", "Mostly", "Inspired by ManasSols"):
        assert name in words
    faces = win.shown.findChildren(Portrait)
    assert len(faces) == 3 and all(not f.whole.isNull() for f in faces) and CHANNEL.endswith("@ManasSols")


def test_eco_mode_is_one_switch_and_slows_the_window_down(win):
    normal = win._beat()
    win.eco.click()
    assert performance.eco(win.app.cfg) and win._beat() > normal
    win.go("diagnostics/performance")
    win.shown.choices["balanced"].click()
    win.refresh()
    assert not win.eco.isChecked()


def test_the_cost_table_names_the_parts(win):
    from PySide6.QtWidgets import QLabel
    win.refresh()
    win.go("diagnostics/performance")
    win.refresh()
    assert "Drawing the window" in [w.text() for w in win.shown.findChildren(QLabel)]


def test_item_waits_show_and_can_be_forgotten(win):
    from PySide6.QtWidgets import QPushButton
    with win.app.cooldowns.attempt("Strange Controller", 1200) as a:
        a.pressing()
        a.used("x")
    win.app.cfg.set("items.sc_br_enabled", True)
    win.refresh()
    assert timer_text(win.app, "Strange Controller")[0].startswith("Used, again in 19 min") or "20 min" in timer_text(win.app, "Strange Controller")[0]
    assert not win.pages["overview"].timers_section.isHidden()
    win.go("farm/sc_br")
    next(b for b in win.shown.findChildren(QPushButton) if b.text() == "Forget the waits").click()
    assert timer_text(win.app, "Strange Controller") == ("Ready", "*good")


def test_the_health_page_scans_without_touching_anything(win):
    win.go("diagnostics/health")
    sent = []
    win.app.guard.release_all = lambda: sent.append(1)
    win.shown.scan()
    assert sent == [] and win.shown.found.text()


def test_the_report_page_draws_the_real_hour(win):
    win.app.stats.add("count", "Fish caught", 7)
    win.go("reports/hour")
    assert win.shown.report.fish == 7 and not win.shown.card.whole.isNull() and not win.shown.send.isEnabled()


def test_every_job_is_explained_and_every_routine_has_one(win):
    for j in JOBS:
        assert len(j.what) > 20 and (not j.switch or isinstance(win.app.cfg.get(j.switch), bool)), j.key
        assert j.route in routes(win)
    assert {r.key for r in win.app.engine.routines} == {j.routine for j in JOBS if j.routine}
    assert {r.switch for r in win.app.engine.routines} <= {j.switch for j in JOBS} | {"merchant.collect_enabled"}


def test_building_the_window_shows_no_stray_ones(tmp_path):
    """A part shown before it has a parent would flash up as a window of its own."""
    from PySide6.QtCore import QEvent, QObject

    class Watch(QObject):
        seen = []

        def eventFilter(self, obj, e):
            if e.type() == QEvent.Type.Show and obj.isWidgetType() and obj.isWindow():
                self.seen.append(obj)
            return False
    qt, watch = make_qt(), Watch()
    qt.installEventFilter(watch)
    app = App(tmp_path / "home")
    w = MainWindow(app)
    wiz = Wizard(app, w)
    qt.processEvents()
    qt.removeEventFilter(watch)
    assert watch.seen == []
    wiz.deleteLater()
    w.close()


def test_job_switches_write_settings_and_choices_set_them(win):
    cfg = win.app.cfg
    win.go("farm/fishing")
    page = win.shown
    row = win.pages["farm"].rows["fishing"]
    assert not cfg.get("fishing.enabled") and not row.box.isChecked()
    QTest.mouseClick(page.big, Qt.MouseButton.LeftButton, pos=QPoint(20, 14))
    win.refresh()
    assert cfg.get("fishing.enabled") and page.word.text() == "On"
    assert row.box.isChecked()
    QTest.mouseClick(page.big, Qt.MouseButton.LeftButton, pos=QPoint(20, 14))
    assert not cfg.get("fishing.enabled") and page.word.text() == "Off"
    win.go("overview")
    home = win.pages["overview"]
    home.choices["Eden"].click()
    assert cfg.get("eden.enabled") and home.choices["Eden"].isChecked() and not home.choices["Fishing"].isChecked()
    win.go("farm/eden")
    assert win.shown.big.isChecked()


def test_the_same_setting_on_two_tabs_stays_the_same(win):
    from foumacro.ui.widgets import Chips
    win.go("farm/sc_br")
    one = win.shown.findChildren(Chips)[0]
    win.go("farm/selector")
    two = win.shown.findChildren(Chips)[0]
    two.buttons["WINDY"].click()
    assert "WINDY" in win.app.cfg.get("items.hold_biomes") and one.buttons["WINDY"].isChecked()


def test_home_says_what_is_still_missing(win):
    app = win.app
    rows = {c.key: c for c in checks(app)}
    assert rows["roblox"].ok is False and rows["server"].ok is None and rows["discord"].ok is None
    app.cfg.set("crafting.enabled", True)
    forget_missing()
    need = {c.key: c for c in checks(app)}["need_crafting"]
    assert need.ok is False and need.page == "farm/crafting" and "Pick at least one" in need.help
    win.go(need.page)
    assert win.shown.problem.count() == 1
    app.cfg.set("crafting.items", ["Warp Potion"])
    forget_missing()
    assert "need_crafting" not in {c.key for c in checks(app)}


def test_the_header_talks_plainly(win):
    e = win.app.engine
    assert headline(win.app)[0] == "Open Sol's RNG to begin"
    win.app.windows = e.services.windows = FakeWindows()
    assert headline(win.app)[0] == "Ready when you are"
    e.start(threaded=False)
    e.step()
    e.pause()
    assert headline(win.app)[0] == "Stopped"
    e.kill()
    assert headline(win.app)[0] == "Terminated"


def test_the_question_mark_explains_a_setting(win):
    from PySide6.QtWidgets import QToolTip

    from foumacro.ui.widgets import About
    win.go("farm/afk")
    mark = win.shown.findChildren(About)[0]
    assert "5 minutes" in mark.text_ and mark.accessibleDescription() == mark.text_
    mark.click()
    assert "5 minutes" in QToolTip.text()
    QToolTip.hideText()


def test_nothing_in_the_header_is_cut_off(win):
    qt = make_qt()
    for key in routes(win):
        win.go(key)
        qt.processEvents()
        for b in (b for b in win.run_buttons.values() if b.isVisible()):
            assert b.height() >= b.sizeHint().height() and b.width() >= b.sizeHint().width(), key


def test_the_top_line_fits_the_smallest_window(win):
    e = win.app.engine
    e.world.set_biome("THE RADIANT FOREST", 1, 1)
    win.app.windows = e.services.windows = FakeWindows()
    e.start(threaded=False)
    e.step()
    e.pause()
    win.resize(win.minimumSize())
    make_qt().processEvents()
    win.refresh()
    make_qt().processEvents()
    boxes = [w.geometry() for w in (*[b for b in win.run_buttons.values() if b.isVisible()], win.biome, win.dot, win.head)]
    assert not any(a.intersects(b) for i, a in enumerate(boxes) for b in boxes[:i])
    assert all(win.strip.rect().contains(b) for b in boxes) and win.head.width() > 150
    win.detail.show_text("a very long line " * 20)
    assert win.detail.text().endswith("…") and win.detail.toolTip() == "a very long line " * 20


def test_quick_biome_choices(win):
    win.go("reports/discord")
    page, cfg = win.shown, win.app.cfg
    page.quick["Rare biomes only"].click()
    assert win.app.alerts.mode("NORMAL") == "off" and win.app.alerts.mode("GLITCHED") == "ids" and win.app.alerts.mode("WINDY") == "off"
    page.modes["WINDY"].pick("post")
    assert win.app.alerts.mode("WINDY") == "post" and not page.quick["Rare biomes only"].isChecked()
    page.quick["Every biome"].click()
    assert cfg.get("alerts.biomes") == {} and page.quick["Every biome"].isChecked()


def test_run_buttons_follow_the_state(win):
    e, b = win.app.engine, win.run_buttons
    usable = lambda: [n for n, w in b.items() if not w.isHidden()]
    win.refresh()
    assert [w.text() for w in b.values()] == ["Terminate   F4", "Start   F1", "Stop   F2", "Continue   F3"]
    assert usable() == ["start"]
    win.app.windows = win.app.engine.services.windows = FakeWindows()
    e.start(threaded=False)
    e.step()
    win.refresh()
    assert usable() == ["kill", "stop"]
    b["stop"].click()
    assert e.state is State.PAUSED and usable() == ["kill", "resume"]
    b["resume"].click()
    assert e.state is State.RUNNING
    b["kill"].click()
    assert e.state is State.KILLED and usable() == ["start"]


def test_link_is_checked_and_hidden(win):
    win.go("profiles/server")
    page, cfg = win.shown, win.app.cfg
    edit = page.link.edit
    assert edit.echoMode() == edit.EchoMode.Password
    edit.setText("https://www.roblox.com/games/15532962292/Sols-RNG")
    assert "public game page" in page.link.verdict.text() and cfg.get("server.link") == ""
    edit.setText(LINK + "  ")
    assert cfg.get("server.link") == LINK
    assert LINK not in page.link.verdict.text()


def test_webhook_is_checked_before_it_is_kept(win):
    from .test_config_and_privacy import HOOK
    win.go("reports/discord")
    box = win.shown.hook
    box.edit.setText("https://evil.example/hook")
    assert not box.test.isEnabled() and win.app.cfg.get("alerts.webhook") == ""
    box.edit.setText(HOOK)
    assert box.test.isEnabled() and win.app.cfg.get("alerts.webhook") == HOOK


def test_drawing_a_region_saves_it_as_fractions(win):
    win.go("diagnostics/screen")
    page = win.shown
    page.use(np.zeros((1080, 1920, 3), np.uint8))
    p = page.picker
    p.resize(960, 540)
    QTest.mousePress(p, Qt.MouseButton.LeftButton, pos=QPoint(96, 54))
    QTest.mouseMove(p, QPoint(192, 108))
    QTest.mouseRelease(p, Qt.MouseButton.LeftButton, pos=QPoint(192, 108))
    roi = win.app.points.get("title.start")
    assert roi.as_list() == pytest.approx([0.1, 0.1, 0.1, 0.1], abs=0.002)
    QTest.keyClick(p, Qt.Key.Key_Right)
    assert win.app.points.get("title.start").x == pytest.approx(roi.x + 1 / 1920, abs=1e-4)
    page._reset()
    assert not win.app.points.is_custom("title.start")


def test_a_sample_can_be_saved_and_checked(win):
    win.go("diagnostics/screen")
    page = win.shown
    rng = np.random.default_rng(0)
    page.use(rng.integers(0, 255, (1080, 1920, 3), np.uint8))
    page.sample.pick("start")
    page._save_sample()
    assert win.app.matcher.has("start")
    page._check()
    assert page.sample_said.text().startswith("Found")


def test_guided_picture_is_kept_only_if_it_shows_the_right_thing(win):
    from foumacro.vision.looks import PLAY_GREEN
    win.go("diagnostics/screen")
    page = win.shown
    frame = np.full((1080, 1920, 3), 40, np.uint8)
    page.use(frame)
    page.keep_guided("start")
    assert not win.app.matcher.has("start") and "step 3" in page.guide_said.text()
    left, top, right, bottom = win.app.points.get("title.start").pixels((1920, 1080))
    frame[top + 20:bottom - 20, left + 100:right - 100] = PLAY_GREEN
    page.use(frame)
    page.keep_guided("start")
    assert win.app.matcher.has("start") and page.guides["start"][0].state == "done"


def test_wizard_walks_through(win):
    w = Wizard(win.app, win)
    for i in range(len(STEPS)):
        assert w.count.text() == f"Step {i + 1} of {len(STEPS)}"
        w._next()
    assert win.app.cfg.get("setup_done")


def test_profile_and_shared_settings_rebuild_the_window(win):
    win.app.cfg.set("fishing.enabled", True)
    win.app.cfg.save_profile("a")
    win.app.cfg.set("fishing.enabled", False)
    win.app.cfg.load_profile("a")
    win.rebuild()
    win.go("farm/fishing")
    assert win.shown.big.isChecked()
    win.app.cfg.import_shared(json.loads(json.dumps(win.app.cfg.shareable())))
    win.rebuild()


def test_dry_run_can_be_switched_live(win):
    from foumacro.input.lease import OpenLease
    win.app.cfg.set("input.dry_run", True)
    assert isinstance(win.app.guard.lease, OpenLease) and win.app.engine.lease is win.app.guard.lease


def test_job_status_in_words(win):
    app, e = win.app, win.app.engine
    app.windows = e.services.windows = FakeWindows()
    craft, afk = BY_KEY["crafting"], BY_KEY["afk"]
    assert job_status(app, BY_KEY["fishing"])[0] == "Turned off"
    app.cfg.set("crafting.enabled", True)
    forget_missing()
    assert job_status(app, craft)[1] == "warn"
    assert "press Start" in job_status(app, afk)[0]
    e.start(threaded=False)
    e.step()
    e.queue.push(Task("anti_afk", "Jump", lambda c: None, due=app.clock.now() + 200))
    assert job_status(app, afk)[0] == "Next time in 3 min"


def test_minimised_it_stops_drawing_and_comes_back(win):
    assert win.timer.isActive()
    win.showMinimized()
    make_qt().processEvents()
    assert not win.timer.isActive()
    win.showNormal()
    make_qt().processEvents()
    assert win.timer.isActive()


def test_performance_choice_is_kept_and_shown(win):
    win.go("diagnostics/performance")
    page = win.shown
    assert page.choices["balanced"].isChecked()
    page.choices["light"].click()
    assert win.app.cfg.get("performance.mode") == "light" and performance.mode(win.app.cfg).scan_s == 2.0
    assert page.rows["memory"].text().endswith("MB") and "CPU" in win.usage.text()


def test_a_friends_settings_and_setups(win, tmp_path, monkeypatch):
    from PySide6.QtWidgets import QFileDialog, QInputDialog
    win.go("profiles/setups")
    page = win.shown
    assert not page.use.isEnabled()
    monkeypatch.setattr(QInputDialog, "getText", lambda *a, **k: ("Night", True))
    page._save()
    assert page.use.isEnabled() and page.pick.currentData() == "Night"
    f = tmp_path / "friend.json"
    f.write_text(json.dumps({"fishing": {"enabled": True}}), encoding="utf-8")
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *a, **k: (str(f), ""))
    page.open_file()
    assert win.app.cfg.get("fishing.enabled") and win.route == "profiles/setups" and win.shown is not page


def test_the_help_file_is_one_button(win, tmp_path, monkeypatch):
    from PySide6.QtWidgets import QFileDialog
    win.go("diagnostics/health")
    page, out = win.shown, tmp_path / "help.zip"
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *a, **k: (str(out), ""))
    page._help()
    assert out.stat().st_size > 500 and "turn on Record what it does" in page.helped.text()
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *a, **k: (str(tmp_path / "no such folder" / "x.zip"), ""))
    page._help()
    assert page.helped.text().startswith("Not saved")
    assert "diagnostics/health" in [e.route for e in win.search.hits("bug report")]
