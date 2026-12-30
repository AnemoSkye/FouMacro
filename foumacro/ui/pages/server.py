"""Your private server link, and getting back into it."""
from __future__ import annotations

from PySide6.QtWidgets import QHBoxLayout, QInputDialog, QLineEdit, QMessageBox, QVBoxLayout

from ...reconnect.links import BadLink, parse
from ...reconnect.manager import STEP_TEXT, STEPS
from ..widgets import Bound, Combo, Mark, Note, Page, Section, button, clear, label, restyle


class SecretEdit(QLineEdit):
    """Hidden until you press Show, so a screenshot or a stream does not give it away."""

    def __init__(self, text: str, placeholder: str):
        super().__init__(text)
        self.setPlaceholderText(placeholder)
        self.setEchoMode(QLineEdit.EchoMode.Password)
        self.eye = button("Show", self._flip)

    def _flip(self) -> None:
        shown = self.echoMode() == QLineEdit.EchoMode.Normal
        self.setEchoMode(QLineEdit.EchoMode.Password if shown else QLineEdit.EchoMode.Normal)
        self.eye.setText("Show" if shown else "Hide")


class LinkBox(QVBoxLayout):
    """The link field with its verdict underneath. Used here and in the setup wizard."""

    def __init__(self, cfg):
        super().__init__()
        self.cfg = cfg
        self.setSpacing(7)
        row = QHBoxLayout()
        self.edit = SecretEdit(cfg.get("server.link"), "https://www.roblox.com/share?code=...&type=Server")
        self.edit.setAccessibleName("Private server link")
        self.edit.setEnabled(not cfg.from_env("server.link"))
        row.addWidget(self.edit, 1)
        row.addWidget(self.edit.eye)
        self.addLayout(row)
        self.verdict = label("", "dim", wrap=True)
        self.addWidget(self.verdict)
        self.edit.textChanged.connect(lambda _: self.check())
        self.check(save=False)

    def check(self, save: bool = True) -> bool:
        text = self.edit.text().strip()
        if not text:
            self.say("Where to find it: open the game's page on Roblox, go to Servers, press the three dots on your server, then Configure", "dim")
            if save:
                self.cfg.set("server.link", "")
            return False
        try:
            link = parse(text)
        except BadLink as e:
            self.say(str(e), "warn")
            return False
        if save:
            self.cfg.set("server.link", link.web)
        self.say(f"That's a good link. {link.short}", "good")
        return True

    def say(self, text: str, role: str) -> None:
        self.verdict.setText(text)
        restyle(self.verdict, role)


class Server(Page):
    def __init__(self, app, go=lambda where: None):
        super().__init__("Private server", "If Roblox disconnects, crashes or freezes, FouMacro takes you back to this server and carries on.")
        self.app, self.cfg, b = app, app.cfg, Bound(app.cfg)
        link = Section("1. Paste your link")
        self.link = LinkBox(self.cfg)
        link.add(self.link, 8)
        line = QHBoxLayout()
        self.saved = Combo([])
        self.saved.setMinimumWidth(200)
        self.use, self.drop = button("Use this one", self._use), button("Remove", self._remove, "quiet")
        for w in (self.saved, self.use, button("Save this link", self._save), self.drop):
            line.addWidget(w)
        line.addStretch(1)
        link.add(line, 10)
        link.add(Note("Your link stays on this PC. FouMacro never asks for your Roblox password, because the browser or app "
                      "you're already signed in to does the joining.", "Safe"), 14)
        self._fill()
        self.add(link)

        test = Section("2. Try it once", "It closes Roblox, joins your server and presses Start. Then you know it works before you go to bed.")
        row = QHBoxLayout()
        self.go = button("Test it now", self._test, "main")
        self.go.setProperty("low", True)
        self.go.setMinimumHeight(38)
        row.addWidget(self.go)
        self.now = label("", "dim", wrap=True)
        row.addWidget(self.now, 1)
        row.setSpacing(16)
        test.add(row, 10)
        self.steps = QVBoxLayout()
        self.steps.setSpacing(6)
        test.add(self.steps, 12)
        self._at, self._failed = "", ""
        self.add(test)

        how = Section("3. Fine-tuning", "You can leave these alone unless something doesn't work.")
        how.row("Rejoin automatically", "When this is off, everything pauses after a disconnect", b.switch("server.auto_reconnect"))
        how.row("Open the link with", "", b.combo("server.method", [("browser", "My browser"), ("direct", "The Roblox app")], 180),
                tip="If your browser keeps asking for permission, tick Always allow, or choose The Roblox app to skip the question.")
        how.row("Make Roblox full screen", "Presses F11 after joining", b.switch("server.fullscreen"),
                tip="Every button position is measured for a full 1920 x 1080 screen.")
        how.row("Give Roblox time to recover", "Sometimes it reconnects without help", b.number("server.grace_s", 0, 120, "s"))
        how.row("Wait for Roblox to open", "", b.number("server.launch_timeout_s", 30, 600, "s"))
        how.row("Wait for the game to load", "", b.number("server.load_timeout_s", 60, 900, "s"),
                tip="On a slow PC, give it a bit more time here.")
        how.row("Give up after", "It then stops and lets you know", b.number("server.max_attempts", 1, 20, "tries"))
        self.add(how)
        self.end()
        self._draw()

    def _fill(self) -> None:
        self.saved.clear()
        rows = self.cfg.get("server.saved")
        for s in rows:
            self.saved.addItem(s.get("name", "?"), s.get("link"))
        if not rows:
            self.saved.addItem("No saved links", None)
        for w in (self.saved, self.use, self.drop):
            w.setEnabled(bool(rows))

    def _use(self) -> None:
        if self.saved.currentData():
            self.link.edit.setText(self.saved.currentData())

    def _save(self) -> None:
        if not self.link.check():
            return
        name, ok = QInputDialog.getText(self, "Save link", "Name")
        if ok and name.strip():
            rest = [s for s in self.cfg.get("server.saved") if s.get("name") != name.strip()]
            self.cfg.set("server.saved", rest + [{"name": name.strip()[:40], "link": self.cfg.get("server.link")}])
            self._fill()

    def _remove(self) -> None:
        name = self.saved.currentText()
        self.cfg.set("server.saved", [s for s in self.cfg.get("server.saved") if s.get("name") != name])
        self._fill()

    def _test(self) -> None:
        if not self.link.check():
            return
        if QMessageBox.question(self, "Test it now?", "Roblox closes if it's open, and then joins your private server."
                                ) == QMessageBox.StandardButton.Yes:
            self._at, self._failed = "", ""
            self._draw()
            self.app.engine.test_reconnect()

    def on_event(self, kind: str, d: dict) -> None:
        if kind == "reconnect":
            if d["step"] == "failed":
                self._failed = f"Attempt {d['attempt']}: {d['text']}"
            else:
                self._at = d["step"]
                if d["step"] == "release":
                    self._failed = "" if d["attempt"] == 1 else self._failed
            self._draw()

    def _draw(self) -> None:
        """Nothing until a rejoin runs. Then every step, with the current one lit."""
        clear(self.steps)
        order = [*STEPS, "done"]
        at = order.index(self._at) if self._at in order else -1
        for i, s in enumerate(STEPS if at >= 0 else ()):
            row = QHBoxLayout()
            row.setSpacing(11)
            row.addWidget(Mark("done" if i < at else "todo"))
            row.addWidget(label(STEP_TEXT[s], "accent" if i == at else "dim" if i < at else "faint", bold=i == at), 1)
            self.steps.addLayout(row)
        self.now.setText("It worked. You're back in your server" if self._at == "done" else self._failed)
        restyle(self.now, "good" if self._at == "done" else "bad" if self._failed else "dim")

    def refresh(self) -> None:
        self.go.setEnabled(not self.app.engine.machine.active)
