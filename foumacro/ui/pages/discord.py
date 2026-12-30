"""Discord alerts: off until you switch them on, and only to your own webhook."""
from __future__ import annotations

import threading

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QGridLayout, QHBoxLayout, QVBoxLayout, QWidget

from ...alerts.biomes import COLOURS, RARE, hexcolour, pretty
from ...alerts.webhook import check_url
from ..widgets import Bound, Combo, Page, Section, button, dot_icon, label, restyle
from .server import SecretEdit

EVENTS = [("run", "A card for each run", "One message that keeps itself up to date: the task, the biome, your fish and what's next"),
          ("biome", "A biome starts", "Only the ones you chose above"),
          ("merchant", "A merchant shows up", "And what was bought"),
          ("aura", "You roll something rare", "You decide how rare under Tasks, Record rare rolls"),
          ("eden", "Eden shows up", ""), ("connection", "Roblox disconnects", "The same message then says when you're back")]
SMALL = [("items", "A Strange Controller or Biome Randomizer is used", "With what it did"), ("crafting", "Something is crafted", ""),
         ("quests", "Quests are finished", ""), ("recovery", "A task got stuck", "If FouMacro has to stop itself, you hear that right away")]
MODES = [("off", "No message"), ("post", "Message"), ("ids", "Message + ping me"), ("everyone", "Message + @everyone")]
QUICK = {"Rare biomes only": lambda n: "ids" if n in RARE else "off", "Every biome": lambda n: "auto",
         "None": lambda n: "off"}
QUICK_SAYS = {"Rare biomes only": "You get pinged for Glitched, Dreamspace and Cyberspace, and hear nothing about the others.",
              "Every biome": "A silent message for each, except Normal. Glitched, Dreamspace and Cyberspace ping @everyone.",
              "None": "No messages about biomes."}


class HookBox(QVBoxLayout):
    """The webhook field, its verdict and the Test button. Used here and in the setup wizard."""

    class _Mail(QWidget):
        done = Signal(bool, str)

    def __init__(self, app):
        super().__init__()
        self.app = app
        self.setSpacing(7)
        row = QHBoxLayout()
        self.edit = SecretEdit(app.cfg.get("alerts.webhook"), "https://discord.com/api/webhooks/...")
        self.edit.setAccessibleName("Discord webhook")
        self.edit.setEnabled(not app.cfg.from_env("alerts.webhook"))
        self.test = button("Send a test", self._test)
        row.addWidget(self.edit, 1)
        row.addWidget(self.edit.eye)
        row.addWidget(self.test)
        self.addLayout(row)
        self.verdict = label("", "dim", wrap=True)
        self.addWidget(self.verdict)
        self._mail = self._Mail()
        self._mail.done.connect(self._tested)
        self.edit.textChanged.connect(lambda _: self.check())
        self.check(save=False)

    def check(self, save: bool = True) -> bool:
        text = self.edit.text().strip()
        bad = check_url(text)
        self.test.setEnabled(not bad)
        if not text:
            self.say("Where to find it: in Discord, open your channel's settings, go to Integrations, Webhooks, New Webhook, then Copy Webhook URL", "dim")
        else:
            self.say(bad or "That looks right. Send a test to make sure", "warn" if bad else "dim")
        if save and (not bad or not text):
            self.app.cfg.set("alerts.webhook", text)
        return not bad

    def say(self, text: str, role: str) -> None:
        self.verdict.setText(text)
        restyle(self.verdict, role)

    def _test(self) -> None:
        self.test.setEnabled(False)
        self.say("Sending", "dim")
        url = self.edit.text().strip()
        threading.Thread(target=lambda: self._mail.done.emit(*self.app.alerts.test(url)), daemon=True).start()

    def _tested(self, ok: bool, why: str) -> None:
        self.test.setEnabled(True)
        self.say("Sent! Have a look in your channel" if ok else why, "good" if ok else "bad")


class Discord(Page):
    def __init__(self, app, go=lambda where: None):
        super().__init__("Discord messages", "Get a message in your own channel when something happens. Nothing is sent anywhere else.")
        self.cfg, b = app.cfg, Bound(app.cfg)
        hook = Section("1. Connect your channel")
        self.hook = HookBox(app)
        hook.add(self.hook, 8)
        hook.row("Send me messages", "Turns everything on this page on or off", b.switch("alerts.enabled", "Send me messages"))
        self.add(hook)

        which = Section("2. Which biomes do you want to hear about?")
        quick = QHBoxLayout()
        self.quick = {}
        for name in QUICK:
            c = button(name, lambda n=name: self._all(n), "chip")
            c.setCheckable(True)
            self.quick[name] = c
            quick.addWidget(c)
        self.each_button = button("Choose for each biome", self._show_each, "link")
        quick.addSpacing(10)
        quick.addWidget(self.each_button)
        quick.addStretch(1)
        which.add(quick, 8)
        self.each = QWidget()
        grid = QGridLayout(self.each)
        grid.setContentsMargins(0, 14, 0, 0)
        grid.setHorizontalSpacing(34)
        grid.setVerticalSpacing(8)
        self.modes = {}
        for i, name in enumerate(COLOURS):
            cell = QHBoxLayout()
            cell.setSpacing(9)
            dot = label()
            dot.setPixmap(dot_icon(hexcolour(name)).pixmap(10, 10))
            cell.addWidget(dot)
            cell.addWidget(label(pretty(name)), 1)
            pick = Combo(MODES)
            pick.setFixedWidth(196)
            pick.setAccessibleName(f"Message for {pretty(name)}")
            pick.currentIndexChanged.connect(lambda _, n=name, w=pick: self._one(n, w.currentData()))
            self.modes[name] = pick
            cell.addWidget(pick)
            grid.addLayout(cell, i // 2, i % 2)
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1)
        self.quick_said = label("", "dim", wrap=True)
        which.add(self.quick_said, 8)
        which.add(self.each)
        self.each.hide()
        self.ids = b.text("alerts.ping_ids", "123456789012345678", 270)
        which.box.addSpacing(8)
        which.row("Who to ping", "Your Discord ID. Put commas between several people", self.ids,
                  tip="In Discord, turn on Developer Mode under Settings, Advanced. Then right-click your name and choose Copy User ID.")
        self.add(which)

        what = Section("3. What else?", "The hourly report and milestones are under Hourly report.")
        for key, title, hint in EVENTS:
            what.row(title, hint, b.switch(f"alerts.events.{key}"))
        self.add(what)
        small = Section("Small updates", "These are collected and arrive together, without a sound.")
        for key, title, hint in SMALL:
            small.row(title, hint, b.switch(f"alerts.events.{key}"))
        small.row("Collect them for", "0 sends each one right away", b.number("alerts.bundle_min", 0, 120, "min"))
        self.add(small)

        extra = Section("Extras")
        extra.row("Include my server link", "Anyone who can read the channel can then join your server", b.switch("alerts.share_server_link"),
                  tip="Only turn this on if everyone in the channel is welcome.")
        extra.row("Include a picture of the game", "Only Roblox, never your desktop", b.switch("alerts.screenshots"))
        wait = Section("Time between two of the same", "Raise these if your channel gets too busy.")
        for key, title, _ in EVENTS[1:]:
            wait.row(title, "", b.number(f"alerts.cooldown_s.{key}", 0, 3600, "s"))
        more = QHBoxLayout()
        self.wait_button = button("Getting too many messages? Set a minimum time between them", self._show_wait, "link")
        more.addWidget(self.wait_button)
        more.addStretch(1)
        extra.add(more, 8)
        self.add(extra)
        self.wait = self.add(wait)
        wait.hide()
        self.end()
        self._draw()

    def _mode(self, name: str) -> str:
        """The stored rule in the words of this page: auto becomes what auto does."""
        mode = self.cfg.get("alerts.biomes").get(name, "auto")
        return ("everyone" if name in RARE else "off" if name == "NORMAL" else "post") if mode == "auto" else mode

    def _draw(self) -> None:
        for name, pick in self.modes.items():
            pick.blockSignals(True)
            pick.pick(self._mode(name))
            pick.blockSignals(False)
        rules = self.cfg.get("alerts.biomes")
        for name, rule in QUICK.items():
            self.quick[name].setChecked(all(rules.get(n, "auto") == rule(n) for n in COLOURS))
        picked = next((n for n, c in self.quick.items() if c.isChecked()), "")
        self.quick_said.setText(QUICK_SAYS.get(picked, "You chose for each biome yourself."))

    def _all(self, name: str) -> None:
        self.cfg.set("alerts.biomes", {n: m for n in COLOURS if (m := QUICK[name](n)) != "auto"})
        self._draw()

    def _one(self, name: str, mode: str) -> None:
        self.cfg.set("alerts.biomes", {**self.cfg.get("alerts.biomes"), name: mode})
        self._draw()

    def _show_wait(self) -> None:
        self.wait.setVisible(self.wait.isHidden())
        self.wait_button.setText("Getting too many messages? Set a minimum time between them" if self.wait.isHidden() else "Hide the times")

    def _show_each(self) -> None:
        self.each.setVisible(self.each.isHidden())
        self.each_button.setText("Choose for each biome" if self.each.isHidden() else "Hide the list")
