"""The Settings page: everything that is not about one task."""
from __future__ import annotations

import json
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFileDialog, QGridLayout, QHBoxLayout, QInputDialog, QMessageBox, QSlider, QWidget

from ... import __version__
from ...core import performance
from ...core.profiler import PROFILER
from ..widgets import Bound, Choice, Combo, KeyButton, Page, Section, button, clear, label

HOTKEYS = [("start", "Start", "Every task you turned on, from the beginning"), ("stop", "Stop", "Halts at once and lets go of all keys"),
           ("resume", "Continue", "Carries on after a stop"), ("kill", "Terminate", "Ends the run and clears the list of waiting tasks")]


class General(Page):
    def __init__(self, app, setup=lambda: None):
        super().__init__("General", "How FouMacro behaves on your PC. The defaults suit most people.")
        b = Bound(app.cfg)
        first = Section("Trying things out")
        first.row("Practice mode", "Shows every step it would take, without pressing a single key", b.switch("input.dry_run"),
                  tip="A safe way to look around first. Turn it off when you want FouMacro to actually play.")
        first.row("Setup guide", "The five steps you saw the first time", button("Open", setup))
        first.row("Record what it does", "Keeps small pictures of the last five minutes in your settings folder", b.switch("record"),
                  tip="Useful when a task goes wrong: the pictures show the exact step. They stay on this PC and only show Roblox.")
        self.add(first)
        pc = Section("When you use the PC at the same time")
        pc.row("If Roblox is behind another window", "", b.combo("input.focus", [
            ("polite", "Wait until I'm away"), ("always", "Bring Roblox to the front")], 220),
            tip="Roblox ignores key presses while another window covers it. That's how Roblox works, and no macro can change it.")
        pc.row("I'm away after", "Without touching the mouse or keyboard", b.number("input.idle_s", 1, 120, "s"))
        pc.row("Where Roblox is running", "", b.combo("input.session", [
            ("desktop", "On this desktop"), ("isolated", "In a Windows session of its own")], 220),
            tip="Only for a second Windows user that is signed in at the same time. A virtual machine doesn't help: Roblox won't start in one.")
        pc.row("Keep the PC awake while it runs", "No sleep and no black screen, or it has nothing to look at", b.switch("input.keep_awake"))
        self.add(pc)
        slow = Section("Pace")
        slow.row("Wait longer between steps", "For when menus open late and clicks come too early", _speed(app.cfg))
        slow.row("Move the mouse smoothly", "It glides like a hand would. Off is a little quicker", b.switch("input.smooth_cursor"))
        self.add(slow)
        more = Section("Advanced")
        more.row("Follow the biome", "For the sky, your messages, the stats and every task that waits for a biome", b.switch("biome_watch.enabled"))
        more.row("Read the biome from", "", b.combo("vision.biome_source", [
            ("log", "Roblox's log (recommended)"), ("template", "My own pictures"), ("both", "Both")], 230),
            tip="The log also works while Roblox is behind other windows. Pictures need names like biome_sand_storm.png.")
        more.row("Answer characters with the keyboard", "Needs UI Navigation turned on in Roblox", b.switch("input.ui_navigation"),
                 tip="Only worth trying if clicks on what a character says keep missing.")
        self.add(more)
        self.add(label(f"FouMacro {__version__}. Free software under the GPL 3.0.", "faint", 9.75, wrap=True))
        self.end()


def _speed(cfg) -> QWidget:
    s = QSlider(Qt.Orientation.Horizontal)
    s.setRange(5, 30)
    s.setFixedWidth(170)
    s.setValue(round(float(cfg.get("input.pace")) * 10))
    s.setAccessibleName("Wait longer between steps")
    out = label("")
    out.setFixedWidth(60)
    say = lambda v: out.setText("Normal" if v == 10 else f"{v / 10:.1f}x")
    say(s.value())
    s.valueChanged.connect(lambda v: (cfg.set("input.pace", v / 10), say(v)))
    box = QWidget()
    row = QHBoxLayout(box)
    row.setContentsMargins(0, 0, 0, 0)
    row.addWidget(s)
    row.addWidget(out)
    return box


class Performance(Page):
    MODES = [("light", "Eco", "For older PCs and laptops. Checks the screen every 2 seconds, reads text on one core, and draws this window less often."),
             ("balanced", "Balanced", "Right for most PCs. Checks the screen once a second."),
             ("quick", "Quick", "For fast PCs. Checks the screen twice a second, so it notices things a little sooner.")]

    def __init__(self, app):
        super().__init__("Performance", "The game comes first. FouMacro only looks at the parts of the screen it needs, and rests in between.")
        self.app = app
        pick = Section("How hard may it work?", "Fishing reacts equally fast in all three.")
        row = QHBoxLayout()
        row.setSpacing(12)
        self.choices = {}
        for key, title, about in self.MODES:
            c = Choice(title, about, lambda k=key: self._choose(k))
            self.choices[key] = c
            row.addWidget(c, 1)
        pick.add(row, 8)
        self.add(pick)
        self.advice = self.add(label("", "dim", wrap=True))
        now = Section("What it uses right now")
        self.rows = {}
        for key, title, hint in (("cpu", "Processor", "Out of 100%, the same way Task Manager counts"),
                                 ("memory", "Memory", ""),
                                 ("looks", "Checking the screen", "Stops by itself while Roblox is behind another window"),
                                 ("reader", "Text reader", "Loads when there is something to read, and frees its memory when there isn't")):
            self.rows[key] = label("", bold=True)
            now.row(title, hint, self.rows[key])
        self.add(now)
        parts = Section("What each part costs", "Over the last minute. The share is of one processor core.")
        self.costs = QGridLayout()
        self.costs.setHorizontalSpacing(22)
        self.costs.setVerticalSpacing(6)
        self.costs.setColumnStretch(0, 1)
        parts.add(self.costs, 8)
        self.add(parts)
        self._costs = None
        game = Section("Make the game itself lighter", "Roblox needs far more than FouMacro does. These help the most:")
        game.row("Lower the graphics", "In Roblox, press Esc, open Settings, set Graphics Mode to Manual and pull Graphics Quality down")
        game.row("Limit the frame rate to 60", "In the same menu, under Maximum Frame Rate")
        game.row("Minimise this window", "FouMacro then stops drawing it completely, and carries on working")
        self.add(game)
        self.end()
        self.refresh()

    def _choose(self, key: str) -> None:
        self.app.cfg.set("performance.mode", key)
        self.refresh()

    def refresh(self) -> None:
        mode, use, snap = performance.mode(self.app.cfg), self.app.usage.look(), self.app.detector.last
        for key, c in self.choices.items():
            c.setChecked(key == mode.key)
        small = "" if mode.key == "light" else performance.small_pc()
        self.advice.setVisible(bool(small))
        self.advice.setText(f"{small}. Eco leaves more of it for Roblox, and fishing stays just as quick." if small else "")
        every = mode.scan_s if self.app.engine.machine.active else performance.PASSIVE_S
        self.rows["cpu"].setText(f"{use.cpu:.1f}%")
        self.rows["memory"].setText(f"{use.memory_mb:.0f} MB")
        self.rows["looks"].setText("Waiting for Roblox" if snap.window is None else
                                   f"Every {every:g} s, takes {snap.scan_ms:.0f} ms")
        self.rows["reader"].setText("Loaded" if self.app.ocr.loaded else "Asleep")
        rows = [(c.name, f"{c.calls}", f"{c.ms:.1f} ms", f"{c.worst_ms:.0f} ms", f"{c.cpu:.1f}%") for c in PROFILER.costs()[:14]]
        if rows != self._costs:
            self._costs = rows
            clear(self.costs)
            for y, row in enumerate([("Part", "Times", "On average", "Longest", "Processor"), *rows] if rows else [("Nothing has run in the last minute",)]):
                for x, text in enumerate(row):
                    self.costs.addWidget(label(text, "faint" if not y else "" if x in (0, 4) else "dim"), y, x,
                                         Qt.AlignmentFlag.AlignRight if x else Qt.AlignmentFlag.AlignLeft)


class Keys(Page):
    def __init__(self, app, mute=lambda on: None):
        super().__init__("Keys", "Click a button, then press the key you want instead.")
        self.app, self.mute = app, mute
        s = Section("For you", "These work while you're in the game too.")
        for name, title, hint in HOTKEYS:
            s.row(title, hint, self._key(f"hotkeys.{name}"))
        self.add(s)
        g = Section("In the game", "Only change these if you changed them in Roblox.")
        g.row("Talk to someone", "", self._key("input.interact_key"))
        g.row("UI Navigation", "Only used when you turned on keyboard answers under Settings, General", self._key("input.nav_key"))
        self.add(g)
        self.end()

    def _key(self, key: str) -> KeyButton:
        now = self.app.cfg.get(key)
        w = KeyButton(now.upper() if len(now) == 1 else now)
        w.picked.connect(lambda k: self.app.cfg.set(key, k if key.startswith("hotkeys") else k.lower()))
        w.listening.connect(self.mute)
        return w


class Share(Page):
    """Saved setups, and passing settings on."""

    def __init__(self, app):
        super().__init__("Profiles", "Keep different setups for different days, or pass yours on to a friend.")
        self.app, self.cfg = app, app.cfg
        s = Section("Your setups", "A setup holds every task and its settings. Your server link, webhook and keys are not part of it.")
        self.pick = Combo([])
        self.pick.setMinimumWidth(220)
        line = QHBoxLayout()
        self.use, self.drop = button("Switch to it", self._load), button("Delete", self._delete, "quiet")
        for w in (self.pick, self.use, button("Save the current setup", self._save), self.drop):
            line.addWidget(w)
        line.addStretch(1)
        s.add(line, 8)
        self.add(s)
        f = Section("With a friend")
        f.row("Send your settings", "Saves a file without your server link, webhook and Discord ID", button("Save a file", self.export))
        f.row("Use a friend's settings", "Your own link and webhook stay as they are", button("Open a file", self.open_file))
        self.add(f)
        self.end()
        self._fill()

    def _fill(self, name: str = "") -> None:
        self.pick.clear()
        names = sorted(self.cfg.get("profiles"))
        for n in names or ["Nothing saved yet"]:
            self.pick.addItem(n, n if names else None)
        for w in (self.pick, self.use, self.drop):
            w.setEnabled(bool(names))
        if name:
            self.pick.pick(name)

    def _save(self) -> None:
        name, ok = QInputDialog.getText(self, "Save this setup", "What would you like to call it?", text=self.pick.currentData() or "")
        if ok and name.strip():
            self.cfg.save_profile(name.strip()[:40])
            self._fill(name.strip()[:40])

    def _load(self) -> None:
        if self.pick.currentData() and self.cfg.load_profile(self.pick.currentData()):
            self.app.reload_ui()

    def _delete(self) -> None:
        name = self.pick.currentData()
        if name and QMessageBox.question(self, "Delete this setup?", f"{name} will be gone. Your current settings stay as they are."
                                         ) == QMessageBox.StandardButton.Yes:
            self.cfg.delete_profile(name)
            self._fill()

    def export(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, "Save my settings for a friend", "foumacro_settings.json", "Settings (*.json)")
        if path:
            Path(path).write_text(json.dumps(self.cfg.shareable(), indent=2, ensure_ascii=False), encoding="utf-8")
            QMessageBox.information(self, "Saved", "The file is ready to send. Your friend adds their own server link and webhook.")

    def open_file(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Open a friend's settings", "", "Settings (*.json)")
        if not path:
            return
        try:
            data = json.loads(Path(path).read_text(encoding="utf-8"))
            if not isinstance(data, dict):
                raise ValueError
        except (OSError, ValueError):
            QMessageBox.warning(self, "That didn't work", "This file doesn't look like FouMacro settings. Ask your friend to save it again.")
            return
        self.cfg.import_shared(data)
        self.app.reload_ui()
