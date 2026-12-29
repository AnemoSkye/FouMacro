"""The hourly report: how the last hour looks right now, and what is sent."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import QHBoxLayout, QLabel, QSizePolicy

from ...alerts.report_card import H, W, draw
from ..widgets import Bound, Page, Section, button, label


class Card(QLabel):
    """The picture, as wide as there is room for."""

    def __init__(self):
        super().__init__()
        self.whole = QPixmap()
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.setAccessibleName("The report as a picture")

    def show_png(self, data: bytes) -> None:
        self.whole.loadFromData(data)
        self._fit()

    def _fit(self) -> None:
        w = min(self.width(), 900)
        self.setFixedHeight(round(w * H / W))
        if not self.whole.isNull():
            k = self.devicePixelRatioF()
            pix = self.whole.scaledToWidth(max(50, round(w * k)), Qt.TransformationMode.SmoothTransformation)
            pix.setDevicePixelRatio(k)
            self.setPixmap(pix)

    def resizeEvent(self, e) -> None:
        super().resizeEvent(e)
        self._fit()


class Hour(Page):
    def __init__(self, app, go):
        super().__init__("Hourly report", "Only what FouMacro really saw and did, counted on your PC.")
        self.app, self.go, b = app, go, Bound(app.cfg)
        now = Section("How it looks right now")
        self.card = Card()
        now.add(self.card, 8)
        line = QHBoxLayout()
        self.send = button("Send this to Discord", self._send)
        line.addWidget(self.send)
        line.addWidget(button("Draw it again", self.draw, "quiet"))
        self.said = label("", "dim", 9.75, wrap=True)
        line.addWidget(self.said, 1)
        now.add(line, 12)
        self.add(now)
        what = Section("Sending it by itself")
        what.row("Every hour", "While the macro runs, and once more when the run ends", b.combo(
            "alerts.report_every_min", [(30, "Every 30 minutes"), (60, "Every hour"), (120, "Every 2 hours"), (360, "Every 6 hours")], 170),
            b.switch("alerts.events.report", "Send the hourly report"))
        what.row("With the picture", "Drawn on your PC. Without it, you get the same numbers as text", b.switch("alerts.report_card"))
        what.row("Milestones", "50 fish, 100 fish, 12 hours in a row, and so on", b.switch("alerts.events.milestone"))
        what.row("A cheerful line now and then", "", b.switch("alerts.fun"))
        self.add(what)
        self.end()
        self.draw()

    def draw(self) -> None:
        wall = self.app.clock.wall()
        self.report = self.app.stats.report(wall - 3600, wall)
        self.card.show_png(draw(self.report, "The last hour"))

    def _send(self) -> None:
        self.draw()
        self.app.reporter.post(self.report, "The last hour")
        self.said.setText("On its way")

    def refresh(self) -> None:
        self.send.setEnabled(self.app.alerts.ready)
        if not self.app.alerts.ready:
            self.said.setText("Connect your channel under Discord messages first")
        elif self.said.text().startswith("Connect"):
            self.said.setText("")
