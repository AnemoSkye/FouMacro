"""One task: its settings on the left. On the right, how it is doing and what you need for it."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QHBoxLayout, QVBoxLayout, QWidget

from .. import theme
from ..jobs import READER, Job, Panel
from ..status import forget_missing, job_status, missing
from ..widgets import Mark, Page, Switch, button, clear, label, restyle


class JobPage(Page):
    def __init__(self, app, job: Job, go=lambda where: None, mute=lambda on: None):
        super().__init__()
        self.app, self.job, self.go = app, job, go
        head = QHBoxLayout()
        head.setSpacing(24)
        words = QVBoxLayout()
        words.setSpacing(4)
        words.addWidget(label(job.title, size=theme.TITLE, bold=True))
        words.addWidget(label(job.what, "dim", wrap=True))
        head.addLayout(words, 1)
        self.big, self.word = None, label("", bold=True)
        if job.switch:
            self.big = Switch(bool(app.cfg.get(job.switch)), f"{job.title}: on or off")
            self.big.toggled.connect(self._switch)
            head.addWidget(self.word, 0, Qt.AlignmentFlag.AlignVCenter)
            head.addSpacing(-12)
            head.addWidget(self.big, 0, Qt.AlignmentFlag.AlignVCenter)
        self.add(head)
        self.problem = QVBoxLayout()
        self.add(self.problem)

        two = self.two = QHBoxLayout()
        two.setSpacing(32)
        left = QVBoxLayout()
        left.setSpacing(30)
        self.live = []                      # sections that show something that changes by itself
        for s in job.build(Panel(app, mute)):
            left.addWidget(s)
            if hasattr(s, "refresh"):
                self.live.append(s)
        if not left.count():
            left.addWidget(label("There is nothing to set up here. Turn it on and it takes care of the rest.", "dim", wrap=True))
        left.addStretch(1)
        two.addLayout(left, 1)
        self.side = self._aside()
        two.addWidget(self.side, 0, Qt.AlignmentFlag.AlignTop)
        self.add(two)
        self.end()
        self._why = None
        self.refresh()

    def resizeEvent(self, e) -> None:
        """Beside the settings while there is room, else under them."""
        super().resizeEvent(e)
        narrow = self.width() < 740
        self.two.setDirection(QHBoxLayout.Direction.TopToBottom if narrow else QHBoxLayout.Direction.LeftToRight)
        self.side.setFixedWidth(max(256, self.width() - 60) if narrow else 256)

    def _aside(self) -> QWidget:
        j, side = self.job, QWidget()
        side.setObjectName("aside")
        side.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        side.setFixedWidth(256)
        box = QVBoxLayout(side)
        box.setContentsMargins(24, 0, 0, 4)
        box.setSpacing(6)

        def part(title: str, *lines) -> None:
            if box.count():
                box.addSpacing(14)
            box.addWidget(label(title, bold=True))
            for w in lines:
                box.addWidget(w)
        self.now = label("", "dim", wrap=True)
        if j.switch:
            part("Right now", self.now)
        needs = [n for n in j.needs if n != READER or not self.app.ocr.available]      # no need to ask for what is there
        if needs:
            part("What you need", *(label(n, "dim", wrap=True) for n in needs))
        if j.tip:
            part("Good to know", label(j.tip, "dim", wrap=True))
        return side

    def _switch(self, on: bool) -> None:
        self.app.cfg.set(self.job.switch, bool(on))
        forget_missing()
        self.refresh()

    def refresh(self) -> None:
        j = self.job
        for s in self.live:
            s.refresh()
        if self.big is not None:
            on = bool(self.app.cfg.get(j.switch))
            if self.big.isChecked() != on:
                self.big.blockSignals(True)
                self.big.setChecked(on)
                self.big.blockSignals(False)
                self.big.update()
            self.word.setText("On" if on else "Off")
            text, role = job_status(self.app, j)
            self.now.setText(text)
            restyle(self.now, role)
        why = missing(self.app).get(j.routine, "") if j.routine else ""
        if why != self._why:
            self._why = why
            clear(self.problem)
            if why:
                line = QHBoxLayout()
                line.setSpacing(10)
                line.addWidget(Mark("look"))
                line.addWidget(label(f"One thing before this can run: {why}.", "warn", wrap=True), 1)
                if "picture" in why:
                    line.addWidget(button("Open Screen", lambda: self.go("diagnostics/screen")))
                self.problem.addLayout(line)
