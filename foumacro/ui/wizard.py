"""First run: five short steps. Each can be skipped and done later on its own page."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog, QHBoxLayout, QStackedWidget, QVBoxLayout, QWidget

from ..core import performance
from . import theme
from .pages.discord import HookBox
from .pages.options import HOTKEYS
from .pages.screen import display_facts
from .pages.server import LinkBox
from .status import forget_missing
from .widgets import Bound, Mark, Note, Row, Section, button, label

STEPS = ("Let's check your screen", "Your private server", "Messages on Discord", "What would you like it to do?", "Three things to remember")


class Wizard(QDialog):
    def __init__(self, app, parent=None):
        super().__init__(parent)
        self.app, self.b = app, Bound(app.cfg)
        self.go_screen = False
        self.setWindowTitle("Set up FouMacro")
        self.setMinimumSize(720, 640)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        above = QWidget()
        above.setObjectName("strip")
        above.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        above.setFixedHeight(92)
        top = QVBoxLayout(above)
        top.setContentsMargins(32, 0, 32, 0)
        top.setSpacing(2)
        self.count = label("", "dim")
        self.head = label("", size=theme.HERO, bold=True)
        top.addStretch(1)
        top.addWidget(self.count)
        top.addWidget(self.head)
        top.addStretch(1)
        outer.addWidget(above)
        box = QVBoxLayout()
        box.setContentsMargins(32, 22, 32, 20)
        box.setSpacing(16)
        outer.addLayout(box, 1)
        self.stack = QStackedWidget()
        for make in (self._screen, self._server, self._discord, self._what, self._know):
            page = QWidget()
            lay = QVBoxLayout(page)
            lay.setContentsMargins(0, 0, 0, 0)
            lay.setSpacing(16)
            make(lay)
            lay.addStretch(1)
            self.stack.addWidget(page)
        box.addWidget(self.stack, 1)
        foot = QHBoxLayout()
        self.back = button("Back", lambda: self.show_step(self.stack.currentIndex() - 1), "quiet")
        self.next = button("Next", self._next, "main")
        self.next.setMinimumSize(96, 38)
        foot.addWidget(self.back)
        foot.addStretch(1)
        foot.addWidget(button("Do this later", self.reject, "quiet"))
        foot.addSpacing(8)
        foot.addWidget(self.next)
        box.addLayout(foot)
        self.show_step(0)

    def show_step(self, i: int) -> None:
        self.stack.setCurrentIndex(i)
        self.head.setText(STEPS[i])
        self.count.setText(f"Step {i + 1} of {len(STEPS)}")
        self.back.setVisible(i > 0)
        self.next.setText("Finish" if i == len(STEPS) - 1 else "Next")
        if i == 0:
            self._check_screen()

    def _next(self) -> None:
        i = self.stack.currentIndex()
        if i + 1 < len(STEPS):
            self.show_step(i + 1)
        else:
            self._finish()

    def _finish(self) -> None:
        self.app.cfg.set("setup_done", True)
        forget_missing()
        self.accept()

    # ---------------------------------------------------------------- steps
    def _screen(self, lay) -> None:
        lay.addWidget(label("Open Sol's RNG in Roblox and press F11 to make it full screen. Then come back and press Check again.", wrap=True))
        s = Section()
        self.rows, self.marks = {}, {}
        for n in ("Monitor", "Windows scale", "Roblox window"):
            line = QHBoxLayout()
            line.setSpacing(12)
            self.marks[n], self.rows[n] = Mark(), Row(n)
            line.addWidget(self.marks[n], 0, Qt.AlignmentFlag.AlignVCenter)
            line.addWidget(self.rows[n], 1)
            s.add(line)
        again = QHBoxLayout()
        again.addWidget(button("Check again", self._check_screen))
        again.addStretch(1)
        s.add(again, 8)
        lay.addWidget(s)
        lay.addWidget(Note("Not everything needs a check mark yet. You can come back to this later, under Troubleshooting, Screen."))

    def _check_screen(self) -> None:
        self.app.windows.find(fresh=True)
        for name, (text, ok) in display_facts(self.app).items():
            self.rows[name].say(text, "warn" if ok is False else "dim")
            self.marks[name].show_state("done" if ok else "look" if ok is False else "todo")

    def _server(self, lay) -> None:
        lay.addWidget(label("Paste the link to your own private server. If Roblox disconnects at night, FouMacro uses it to bring you back.", wrap=True))
        self.link = LinkBox(self.app.cfg)
        lay.addLayout(self.link)
        s = Section()
        s.row("Rejoin automatically", "After a disconnect, crash or freeze", self.b.switch("server.auto_reconnect"))
        lay.addWidget(s)
        lay.addWidget(Note("The first time, your browser may ask whether to open Roblox. Tick Always allow, so it also works while you sleep."))
        lay.addWidget(Note("FouMacro never asks for your Roblox password and never reads your cookies.", "Safe"))

    def _discord(self, lay) -> None:
        lay.addWidget(label("FouMacro can message you when a rare biome starts, a merchant shows up or something goes wrong. "
                            "You can skip this if you don't use Discord.", wrap=True))
        self.hook = HookBox(self.app)
        lay.addLayout(self.hook)
        s = Section()
        s.row("Send me messages", "You choose which ones under Reports, Discord messages", self.b.switch("alerts.enabled"))
        lay.addWidget(s)
        lay.addWidget(Note("Keep your webhook to yourself. Anyone who has it can post in your channel."))

    def _what(self, lay) -> None:
        s = Section()
        for key, title, hint in (("anti_afk.enabled", "Stay in the game", "Jumps now and then, so Roblox doesn't disconnect you"),
                                 ("fishing.enabled", "Fishing", "Catches fish and sells them for you"),
                                 ("fishing.vip", "I own the VIP pass", "Matters for fishing, because VIP makes you walk faster"),
                                 ("items.sc_br_enabled", "Change the biome", "Uses Strange Controllers and Biome Randomizers"),
                                 ("merchant.enabled", "Tell me about merchants", "When Mari, Jester or Rin shows up")):
            s.row(title, hint, self.b.switch(key))
        lay.addWidget(s)
        small = performance.small_pc()
        if small and performance.mode(self.app.cfg).key == "balanced" and not self.app.cfg.get("setup_done"):
            self.app.cfg.set("performance.mode", "light")
            lay.addWidget(Note(f"{small}, so Eco mode is on. The switch is at the bottom left of the window.", "Eco"))
        lay.addWidget(Note("Start small. One or two tasks is plenty for the first day, and there are more in the menu later."))

    def _know(self, lay) -> None:
        keys = self.app.cfg.get("hotkeys")
        rows = Section()
        for title, text in ((f"{keys['start']} starts, {keys['stop']} stops", "They work inside the game too. Stopping lets go of every key at once"),
                            ("Leave the mouse alone while it works", f"Need your PC for a moment? {keys['stop']} stops and {keys['resume']} continues. {keys['kill']} ends the run for good"),
                            ("Keep Roblox in front", "It ignores key presses while another window covers it")):
            rows.row(title, text)
        lay.addWidget(rows)
        lay.addWidget(label("All keys: " + ", ".join(f"{keys[n]} {t.lower()}" for n, t, _ in HOTKEYS), "dim", wrap=True))
        lay.addWidget(Note("Got one more minute? Two pictures of the game help it find its way back after a disconnect."))
        line = QHBoxLayout()
        line.addWidget(button("Finish and take the pictures", self._pictures))
        line.addStretch(1)
        lay.addLayout(line)

    def _pictures(self) -> None:
        self.go_screen = True
        self._finish()
