"""Draws every page to PNG without a screen, for checking the layout. Uses made-up data in a throwaway folder.

    QT_QPA_PLATFORM=offscreen python tools/render_ui.py out_folder
"""
from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import numpy as np  # noqa: E402
from PySide6.QtGui import QPainter, QPixmap  # noqa: E402

from foumacro.alerts.biomes import COLOURS  # noqa: E402
from foumacro.app import App  # noqa: E402
from foumacro.core.cooldowns import Record  # noqa: E402
from foumacro.core.health import Incident  # noqa: E402
from foumacro.core.state import State  # noqa: E402
from foumacro.core.tasks import Task  # noqa: E402
from foumacro.input.windows import Window  # noqa: E402
from foumacro.ui.main_window import MainWindow, make_qt  # noqa: E402
from foumacro.ui.sky import paint_sky  # noqa: E402
from foumacro.ui.wizard import STEPS, Wizard  # noqa: E402

LINK = "https://www.roblox.com/share?code=0123456789abcdef0123456789abcdef&type=Server"


def pretend(app) -> None:
    """A run in progress."""
    cfg = app.cfg
    cfg.update({"server.link": LINK, "fishing.enabled": True, "crafting.enabled": True, "crafting.items": ["Warp Potion"],
                "items.sc_br_enabled": True, "merchant.buy": {"Mari": {"Void Coin": None, "Lucky Penny": 5}, "Jester": {}, "Rin": {}},
                "items.pop": {"GLITCHED": {"Heavenly Potion": 2}}, "setup_done": True})
    now, wall = app.clock.now(), app.clock.wall()
    past = [(171, "WINDY"), (150, "NORMAL"), (131, "SNOWY"), (118, "NORMAL"), (96, "RAINY"), (74, "STARFALL"), (61, "NORMAL"),
            (40, "HELL"), (29, "NORMAL"), (11, "SAND STORM")]
    app.stats._rows = [(wall - 172 * 60, "run", "started", 1.0)] + [(wall - m * 60, "biome", b, 1.0) for m, b in past] + [
        (wall - 9000 + i * 60, "count", "Fish caught", 1.0) for i in range(140)] + [
        (wall - 4000, "count", "Sells", 6.0), (wall - 4000, "count", "Biome Randomizer", 4.0), (wall - 3000, "merchant", "Mari", 2.0)]
    e = app.engine
    e.machine._state = State.RUNNING
    e.started_at, e.phase, e.step_name = now - 172 * 60, "Fishing", "Waiting for a bite"
    e.world.set_biome("SAND STORM", now - 11 * 60, wall - 11 * 60)
    e.watchdog.arm()
    e.watchdog._last -= 9
    for tool, wait, ago_s in (("Strange Controller", 1200, 260), ("Biome Randomizer", 2100, 900)):
        app.cooldowns._rows[tool] = Record(wall - ago_s + wait, wall - ago_s, wall - ago_s, "used", "Normal became Hell", 0, 3)
    app.stats._rows += [(wall - 2400, "item", "Strange Controller:used", 1.0), (wall - 1190, "item", "Strange Controller:used", 1.0),
                        (wall - 1700, "item", "Biome Randomizer:used", 1.0), (wall - 800, "aura", "Lunar", 5_000_000.0)] + [
        (wall - 3500 + i * 17, "count", "Fish caught", 1.0) for i in range(190)]
    app.stats._rows.sort(key=lambda q: q[0])
    e.health.incidents.append(Incident(wall - 1500, "fishing", "Fishing", "Selling to Flarg", "menu open", "Flarg's shop was still open", "popups", 1, "worked"))
    e.health.incidents.append(Incident(wall - 300, "crafting", "Crafting", "Walking: cauldron", "standing still", "Nothing on screen changed for 35 s", "reset", 2))
    nothing = lambda ctx: None
    e.queue.push(Task("crafting", "Crafting Warp Potion", nothing, due=now + 840))
    e.queue.push(Task("sc_br", "Strange Controller and Biome Randomizer", nothing, due=now + 200))
    e.queue.push(Task("merchant", "Buying from Mari", nothing, due=now + 12, attempts=1))
    s = app.detector.last
    s.window, s.screen, s.scan_ms, s.fps = Window(1, 1, "Roblox", (0, 0, 1920, 1080), True), "in_game", 21, 2.0


def main(out: Path) -> None:
    out.mkdir(parents=True, exist_ok=True)
    app = App(Path(tempfile.mkdtemp()))
    qt = make_qt()
    pretend(app)
    w = MainWindow(app)
    w.show()

    def shoot(name: str, widget=w) -> None:
        qt.processEvents()
        w.refresh()
        qt.processEvents()
        widget.grab().save(str(out / f"{name}.png"))
    for name, page in w.pages.items():
        for tab in page.tabs if hasattr(page, "tabs") else [""]:
            route = f"{name}/{tab}" if tab else name
            w.go(route)
            if tab == "screen":
                y, x = np.mgrid[0:1080, 0:1920]
                w.shown.use(np.stack([x // 16, 40 + y // 12, 90 + x // 30], -1).astype(np.uint8))
            shoot(route.replace("/", "_"))
            if hasattr(w.shown, "widget"):
                w.shown.widget().grab().save(str(out / f"{route.replace('/', '_')}_full.png"))
    w.show_drawer(True)
    w.go("farm/fishing")
    shoot("drawer")
    w.show_drawer(False)
    w.search.setText("cooldown")
    shoot("search")
    w.search.clear()
    e = app.engine
    e.machine._state = State.IDLE
    e.watchdog.disarm()
    w.go("overview")
    shoot("overview_before")
    wiz = Wizard(app, w)
    wiz.show()
    for i in range(len(STEPS)):
        wiz.show_step(i)
        shoot(f"wizard_{i + 1}", wiz)
    sheet = QPixmap(1200, len(COLOURS) * 120)
    p = QPainter(sheet)
    for i, name in enumerate(COLOURS):
        p.save()
        p.translate(0, i * 120)
        p.setClipRect(0, 0, 1200, 118)
        paint_sky(p, 1200, 118, name)
        p.restore()
    p.end()
    sheet.save(str(out / "skies.png"))
    app.engine.machine._state = State.IDLE


if __name__ == "__main__":
    main(Path(sys.argv[1] if len(sys.argv) > 1 else "ui_shots"))
