"""The window: five places on the left, the sky with what is happening and the four run buttons on top, the page under it, and
a status drawer at the right edge for whoever wants it."""
from __future__ import annotations

import sys

from PySide6.QtCore import QEvent, QObject, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QCursor, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QPushButton,
    QSizePolicy,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from ..alerts.biomes import pretty
from ..core import performance
from ..core.profiler import span
from ..core.state import State
from . import theme, tips
from .drawer import Drawer
from .pages.discord import Discord
from .pages.farm import Farm
from .pages.health import Health
from .pages.home import Home
from .pages.hub import Hub, Tab
from .pages.log import Log
from .pages.options import General, Keys, Performance, Share
from .pages.reports import Hour
from .pages.screen import Screen
from .pages.server import Server
from .pages.stats import Stats
from .search import Search
from .sky import Sky
from .status import biome_line, headline, state_pill
from .widgets import Pill, Switch, button, label
from .wizard import Wizard

PLACES = {      # the five places: name, and what it is for
    "overview": ("Overview", "What to do first, and how the run is going."),
    "farm": ("Farming & Items", "Every job with its switch: fishing, biomes, auras, merchants, crafting and quests."),
    "reports": ("Webhooks & Reports", "The hourly report, your stats, and what gets sent to Discord."),
    "profiles": ("Profiles", "Saved setups, your private server, the F1 to F4 keys, and how FouMacro behaves."),
    "diagnostics": ("Diagnostics", "Health check, performance, your screen, and the log."),
}
RAIL_WIDTH = 214
SKY_TALL, SKY_LOW = 176, 76
QUIET_MS = 1500             # between two updates while another window is in front
TIP_S = 14


RUN = {     # the four buttons, in the order of their keys: title, look, what it calls, tip
    "start": ("Start", "run", "start", "Starts every job you turned on, from the beginning. After this, leave the mouse and keyboard alone."),
    "stop": ("Stop", "run", "stop", "Halts at once and lets go of all keys, so you can use your PC. Continue picks up from here."),
    "resume": ("Continue", "run", "resume", "Carries on after a stop. The job that was busy starts again from its beginning."),
    "kill": ("Terminate", "run", "terminate", "Ends the run for good: lets go of every key at once and clears the list of waiting jobs."),
}


class Bridge(QObject):
    """Engine events come from other threads; a queued signal brings them to the window's own."""

    event = Signal(str, object)


class TipBar(QWidget):
    """Explains what is pointed at or tabbed to. Otherwise shows the page's tips, one after another."""

    def __init__(self):
        super().__init__()
        self.setObjectName("tips")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        self.setFixedHeight(52)
        row = QHBoxLayout(self)
        row.setContentsMargins(30, 6, 22, 6)
        row.setSpacing(14)
        self.head = label("Tip", "moon", bold=True)
        row.addWidget(self.head)
        self.text = label("", wrap=True)
        row.addWidget(self.text, 1)
        self.more = button("Next tip", self.next, "quiet")
        row.addWidget(self.more)
        self._tips, self._i, self._about, self._keep = [""], 0, "", None
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.next)
        self.timer.start(TIP_S * 1000)
        self.look = QTimer(self)
        self.look.timeout.connect(self._pointed)
        self.look.start(150)
        QApplication.instance().focusChanged.connect(self._tabbed)

    def rest(self, on: bool) -> None:
        """No need to follow the mouse or change tips while nobody is looking."""
        for t in (self.timer, self.look):
            if on:
                t.stop()
            elif not t.isActive():
                t.start()

    def show_page(self, key: str) -> None:
        self._tips, self._i = tips.for_page(key), 0
        self._draw()

    def next(self) -> None:
        self._i = (self._i + 1) % len(self._tips)
        self.timer.start()
        self._draw()

    def about(self, text: str) -> None:
        if text != self._about:
            self._about = text
            self._draw()

    def _draw(self) -> None:
        self.head.setText("About this" if self._about else "Tip")
        self.text.setText(self._about or self._tips[self._i])

    @staticmethod
    def _tip_of(w) -> str:
        while w is not None:
            if w.property("tip"):
                return w.property("tip")
            w = w.parentWidget()
        return ""

    def _pointed(self) -> None:
        if not self.window().isActiveWindow():
            return
        pos = QCursor.pos()
        if self._keep is not None and pos == self._keep:
            return                              # the keyboard chose what to explain, and the mouse has not moved since
        self._keep = None
        self.about(self._tip_of(QApplication.widgetAt(pos)))

    def _tabbed(self, _old, new) -> None:
        text = self._tip_of(new)
        if text and new.window() is self.window():
            self._keep = QCursor.pos()
            self.about(text)


class MainWindow(QMainWindow):
    def __init__(self, app):
        super().__init__()
        self.app = app
        app.reload_ui = self.rebuild
        self.setWindowTitle("FouMacro")
        self.setWindowIcon(theme.app_icon())
        self.resize(1280, 820)
        self.setMinimumSize(1140, 640)
        body = QWidget()
        body.setObjectName("body")
        self.setCentralWidget(body)
        body.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        body.setFocus()                         # else the first line of the menu starts out with a ring around it
        whole = QHBoxLayout(body)
        whole.setContentsMargins(0, 0, 0, 0)
        whole.setSpacing(0)
        whole.addWidget(self._rail())
        box = QVBoxLayout()
        box.setSpacing(0)
        whole.addLayout(box, 1)
        box.addWidget(self._header())
        middle = QHBoxLayout()
        middle.setSpacing(0)
        box.addLayout(middle, 1)
        self.stack = QStackedWidget()
        middle.addWidget(self.stack, 1)
        self.drawer = Drawer(app, self.go, lambda: self.show_drawer(False))
        middle.addWidget(self.drawer)
        self.drawer.setVisible(bool(app.cfg.get("ui.drawer")))
        self.tips = TipBar()
        box.addWidget(self.tips)
        self.pages: dict[str, QWidget] = {}
        self._build()

        self.bridge = Bridge()
        self.bridge.event.connect(self._event, Qt.ConnectionType.QueuedConnection)
        for kind in ("state", "run", "reconnect"):
            app.bus.on(kind, lambda k, d: self.bridge.event.emit(k, d))
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.refresh)
        self.timer.start(self._beat())
        for i, key in enumerate(PLACES, 1):
            QShortcut(QKeySequence(f"Ctrl+{i}"), self, lambda k=key: self.go(k))
        QShortcut(QKeySequence("Ctrl+K"), self, lambda: (self.search.setFocus(), self.search.selectAll()))
        self.refresh()

    # ---------------------------------------------------------------- frame
    def _rail(self) -> QWidget:
        side = QWidget()
        side.setObjectName("menu")
        side.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        side.setFixedWidth(RAIL_WIDTH)
        box = QVBoxLayout(side)
        box.setContentsMargins(12, 16, 12, 12)
        box.setSpacing(4)
        brand = QHBoxLayout()
        brand.setContentsMargins(8, 0, 0, 10)
        brand.setSpacing(10)
        mark = QLabel()
        mark.setPixmap(theme.app_icon(28).pixmap(28, 28))
        brand.addWidget(mark)
        brand.addWidget(label("FouMacro", size=13, bold=True), 1)
        box.addLayout(brand)
        self.nav: dict[str, QPushButton] = {}
        for i, (key, (title, about)) in enumerate(PLACES.items(), 1):
            b = button(f"  {title.replace('&', '&&')}", lambda k=key: self.go(k), "rail")
            b.setCheckable(True)
            b.setIcon(theme.icon(key))
            b.setIconSize(QSize(20, 20))
            b.setProperty("tip", f"{about} Ctrl+{i} opens it as well.")
            b.setAccessibleName(title)
            self.nav[key] = b
            box.addWidget(b)
        box.addStretch(1)
        eco = QHBoxLayout()
        eco.setContentsMargins(10, 0, 4, 0)
        self.eco = Switch(performance.eco(self.app.cfg), "Eco mode")
        self.eco.toggled.connect(self._eco)
        words = label("Eco mode", bold=True)
        tip = "For laptops and older PCs: looks at the game less often, reads text on one core and draws this window less often. Fishing stays as quick."
        for w in (words, self.eco):
            w.setProperty("tip", tip)
        eco.addWidget(words, 1)
        eco.addWidget(self.eco)
        box.addLayout(eco)
        self.usage = button("", lambda: self.go("diagnostics/performance"), "quiet")
        self.usage.setProperty("tip", "What FouMacro itself uses of your PC right now. Click to see which part costs what.")
        self.usage.setAccessibleName("What FouMacro uses of your PC")
        box.addWidget(self.usage, 0, Qt.AlignmentFlag.AlignLeft)
        return side

    def _eco(self, on: bool) -> None:
        self.app.cfg.set("performance.mode", "light" if on else "balanced")
        self.pace()

    def _beat(self) -> int:
        """Milliseconds between two updates of the window."""
        fast = round(1000 * performance.mode(self.app.cfg).ui_s)
        return fast if self.isActiveWindow() else max(QUIET_MS, 2 * fast)

    def show_drawer(self, on: bool) -> None:
        self.drawer.setVisible(on)
        self.status.setChecked(on)
        self.app.cfg.set("ui.drawer", on)
        if on:
            self.drawer.refresh()

    def _header(self) -> QWidget:
        self.sky = Sky()
        self.sky.setProperty("tip", "The sky shows the biome you're in right now.")
        row = QHBoxLayout(self.sky)
        row.setContentsMargins(30, 10, 22, 10)
        row.setSpacing(10)
        words = QVBoxLayout()
        words.setSpacing(3)
        words.addStretch(1)
        self.head = label("", size=23, bold=True)
        self.detail = label("", wrap=True)
        self.biome = label("", "dim")
        self.head.setWordWrap(True)
        top = QHBoxLayout()
        top.setSpacing(12)
        self.pill = Pill()
        top.addWidget(self.pill)
        self.biome.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)      # gives way to the buttons
        top.addWidget(self.biome, 1)
        words.addWidget(self.head)
        words.addWidget(self.detail)
        words.addLayout(top)
        words.addStretch(1)
        row.addLayout(words, 5)
        row.addStretch(2)
        self.run_buttons = {}
        for name, (title, kind, press, tip) in RUN.items():
            b = button("", lambda press=press: self._press(press), kind)
            b.setProperty("tip", tip)
            self.run_buttons[name] = b
        side = QVBoxLayout()
        self.keys = QGridLayout()
        self.keys.setSpacing(8)
        side.addStretch(1)
        side.addLayout(self.keys)
        side.addStretch(1)
        row.addLayout(side)
        tools = self.tools = QVBoxLayout()
        tools.setSpacing(7)
        self.search = Search(self)
        self.search.setProperty("tip", "Type a word of what you're looking for, such as VIP or cooldown. Enter opens it.")
        self.status = button("Status", role="sky")
        self.status.setCheckable(True)
        self.status.setChecked(bool(self.app.cfg.get("ui.drawer")))
        self.status.clicked.connect(self.show_drawer)
        self.status.setProperty("tip", "Opens or closes the panel at the side: the next jobs, item timers and what just happened.")
        tools.addStretch(1)
        tools.addWidget(self.search)
        tools.addWidget(self.status)
        tools.addStretch(1)
        self.search.setFixedWidth(158)
        row.addSpacing(6)
        row.addLayout(tools)
        self._tall: bool | None = None
        self._lay_header(True)
        return self.sky

    def _lay_header(self, tall: bool) -> None:
        """Roomy on Overview. One line everywhere else, to leave the space to the page."""
        if tall == self._tall:
            return
        self._tall = tall
        for i, b in enumerate(self.run_buttons.values()):
            self.keys.removeWidget(b)
            self.keys.addWidget(b, *(divmod(i, 2) if tall else (0, i)))
            b.setProperty("low", not tall)
            b.style().unpolish(b)
            b.style().polish(b)
            b.setMinimumWidth(148 if tall else 114)
        self.sky.setFixedHeight(SKY_TALL if tall else SKY_LOW)
        self.sky.moon, self.sky.disc = (0.44, True) if tall else (0.36, False)
        self.sky.layout().setStretch(1, 2 if tall else 0)
        self.head.setFont(theme.ui_font(23 if tall else 14, theme.QFont.Weight.DemiBold))
        self.detail.setVisible(tall)
        self.tools.setDirection(QHBoxLayout.Direction.TopToBottom if tall else QHBoxLayout.Direction.LeftToRight)

    def _build(self) -> None:
        app, go = self.app, self.go
        mute = lambda on: setattr(app.hotkeys, "muted", on)
        self.pages = {
            "overview": Home(app, go),
            "farm": Farm(app, go, mute),
            "reports": Hub(app.cfg, "reports", [
                Tab("hour", "Hourly report", lambda: Hour(app, go), "alerts.events.report"), Tab("stats", "Stats", lambda: Stats(app)),
                Tab("discord", "Discord messages", lambda: Discord(app, go), "alerts.enabled")], go),
            "profiles": Hub(app.cfg, "profiles", [
                Tab("setups", "Profiles", lambda: Share(app)), Tab("server", "Private server", lambda: Server(app, go)),
                Tab("keys", "Keys", lambda: Keys(app, mute)), Tab("general", "General", lambda: General(app, self.setup))], go),
            "diagnostics": Hub(app.cfg, "diagnostics", [
                Tab("health", "Health check", lambda: Health(app, go)), Tab("performance", "Performance", lambda: Performance(app)),
                Tab("screen", "Screen", lambda: Screen(app, go)), Tab("log", "Log", lambda: Log(app))], go),
        }
        for p in self.pages.values():
            self.stack.addWidget(p)
        self.search.forget()
        self.go("overview")

    def every_page(self):
        """(route, page, where it is in words) of everything there is. Makes what wasn't opened yet."""
        for name, page in self.pages.items():
            place = PLACES[name][0]
            for key, tab in getattr(page, "tabs", {"": None}).items():
                yield (f"{name}/{key}", page.make(key), f"{place}, {tab.title}") if key else (name, page, place)

    def rebuild(self) -> None:
        """After a saved setup or an import changed many settings at once."""
        here = self.route
        for p in self.pages.values():
            self.stack.removeWidget(p)
            p.deleteLater()
        self._build()
        self.go(here)

    def go(self, route: str) -> None:
        """Open a page, or one of its tabs: 'reports' or 'reports/discord'."""
        name, _, tab = route.partition("/")
        page = self.pages[name]
        self.route = f"{name}/{page.open(tab)}" if hasattr(page, "tabs") else name
        self.stack.setCurrentWidget(page)
        for k, b in self.nav.items():
            b.setChecked(k == name)
        self._lay_header(name == "overview")
        self.tips.show_page(self.route)
        self.refresh()

    @property
    def shown(self) -> QWidget:
        """The page or tab that is open."""
        page = self.pages[self.route.partition("/")[0]]
        return page.page if hasattr(page, "tabs") else page

    # ---------------------------------------------------------------- run controls
    def _press(self, name: str) -> None:
        getattr(self.app, name)()
        self.refresh()

    def refresh(self) -> None:
        with span("Drawing the window"):
            self._refresh()

    def _refresh(self) -> None:
        e, keys = self.app.engine, self.app.cfg.get("hotkeys")
        title, detail = headline(self.app)
        self.head.setText(title)
        self.detail.setText(detail)
        self.biome.setText((biome_line(self.app) if self._tall else pretty(e.world.biome) if e.world.biome else "") + ((". " if self._tall else "  ") + ("Practice mode, so no keys are pressed" if self._tall else "Practice mode") if self.app.cfg.get("input.dry_run") else ""))
        self.sky.show_biome(e.world.biome)
        halted, on = e.state is State.PAUSED, e.machine.active
        can = {"start": (not on or halted) and e.state is not State.STOPPING, "stop": on and not halted, "resume": halted, "kill": on}
        for name, b in self.run_buttons.items():
            b.setText(f"{RUN[name][0]}   {keys[name]}")
            b.setEnabled(can[name])
            first = name == ("resume" if halted else "stop" if on else "start")
            if b.property("next") != first:         # restyling is the dear part, so only when it changed
                b.setProperty("next", first)
                b.style().unpolish(b)
                b.style().polish(b)
        self.usage.setText(self.app.usage.look().text)
        self.pill.show_state(*state_pill(self.app))
        eco = performance.eco(self.app.cfg)
        if self.eco.isChecked() != eco:
            self.eco.blockSignals(True)
            self.eco.setChecked(eco)
            self.eco.blockSignals(False)
            self.eco.update()
        if self.drawer.isVisible():
            self.drawer.refresh()
        page = self.stack.currentWidget()
        if hasattr(page, "refresh"):
            page.refresh()

    def _event(self, kind: str, data: dict) -> None:
        for p in self.pages.values():
            if hasattr(p, "on_event"):
                p.on_event(kind, data)
        if not self.isMinimized():
            self.refresh()

    # ---------------------------------------------------------------- setup, and staying out of the way
    def setup(self) -> None:
        w = Wizard(self.app, self)
        w.exec()
        self.rebuild()
        self.raise_()                           # Windows hands the front to another program when the guide closes
        self.activateWindow()
        if w.go_screen:
            self.go("diagnostics/screen")

    def changeEvent(self, e) -> None:
        """Minimised, nothing is drawn or looked up. Behind another window, only now and then."""
        super().changeEvent(e)
        if e.type() in (QEvent.Type.WindowStateChange, QEvent.Type.ActivationChange) and hasattr(self, "timer"):
            self.pace()

    def pace(self) -> None:
        if self.isMinimized():
            self.timer.stop()
        else:
            self.timer.start(self._beat())
            self.refresh()
        self.tips.rest(not self.isActiveWindow() or self.isMinimized())

    def closeEvent(self, e) -> None:
        self.timer.stop()
        self.app.close()
        e.accept()


def make_qt() -> QApplication:
    qt = QApplication.instance() or QApplication(sys.argv[:1])
    qt.setStyle("Fusion")
    qt.setApplicationName("FouMacro")
    qt.setFont(theme.ui_font())
    qt.setStyleSheet(theme.SHEET)
    return qt


def run(app) -> int:
    qt = make_qt()
    w = MainWindow(app)
    w.show()
    app.open()
    if not app.cfg.get("setup_done"):
        QTimer.singleShot(200, w.setup)
    code = qt.exec()
    app.close()
    return code
