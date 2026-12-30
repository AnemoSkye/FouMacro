"""Who made FouMacro, who tested it, and what inspired it."""
from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtCore import QRectF, QSize, Qt, QUrl
from PySide6.QtGui import QDesktopServices, QPainter, QPainterPath, QPixmap
from PySide6.QtWidgets import QHBoxLayout, QVBoxLayout, QWidget

from ... import __version__
from ...vision.roi import DATA
from .. import theme
from ..widgets import Page, Section, button, label

CHANNEL = "https://www.youtube.com/@ManasSols"


@dataclass(frozen=True)
class Person:
    name: str
    role: str
    discord: str
    picture: str
    about: str = ""


FOUNEL = Person("Founel", "Creator and project lead", "raendakyato", "founel.jpg",
                "FouMacro is Founel's project: the idea, what goes into it, how it looks and feels, and testing it in the game.")
HELPERS = (Person("Prae", "Tester and contributor", "yuzuteio", "prae.jpg"),
           Person("AnemoSkye", "Tester and contributor", "anemoskye", "anemoskye.jpg"))
TESTERS = ("Yukina", "Mostly")


class Portrait(QWidget):
    """A round picture."""

    def __init__(self, person: Person, size: int):
        super().__init__()
        self.whole = QPixmap(str(DATA / "people" / person.picture))
        self.setFixedSize(QSize(size, size))
        self.setAccessibleName(f"{person.name}'s picture")

    def paintEvent(self, _) -> None:
        p = QPainter(self)
        p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        ring = QPainterPath()
        ring.addEllipse(QRectF(self.rect()))
        p.setClipPath(ring)
        p.drawPixmap(self.rect(), self.whole)


def card(person: Person, size: int) -> QHBoxLayout:
    row = QHBoxLayout()
    row.setSpacing(18)
    row.addWidget(Portrait(person, size), 0, Qt.AlignmentFlag.AlignTop)
    words = QVBoxLayout()
    words.setSpacing(3)
    words.addStretch(1)
    words.addWidget(label(person.name, size=theme.TITLE if person.about else theme.HEAD, bold=True))
    words.addWidget(label(person.role))
    if person.about:
        words.addWidget(label(person.about, "dim", wrap=True))
    tag = label(f"Discord: {person.discord}", "dim", theme.SMALL)
    tag.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
    words.addWidget(tag)
    words.addStretch(1)
    row.addLayout(words, 1)
    return row


class Credits(Page):
    def __init__(self, app):
        super().__init__("Credits", "The people behind FouMacro.")
        lead = Section()
        lead.add(card(FOUNEL, 104))
        self.add(lead)
        crew = Section("Testers and contributors", "They tried it in the game, reported what broke and helped shape it.")
        two = QHBoxLayout()
        two.setSpacing(24)
        for p in HELPERS:
            two.addLayout(card(p, 72), 1)
        crew.add(two, 12)
        self.add(crew)
        more = Section("Also tested by")
        more.add(label(" and ".join(TESTERS), wrap=True), 6)
        self.add(more)
        foot = QHBoxLayout()
        foot.setSpacing(6)
        foot.addWidget(label("Inspired by ManasSols", "faint", theme.SMALL))
        link = button("@ManasSols on YouTube", lambda: QDesktopServices.openUrl(QUrl(CHANNEL)), "link")
        link.setFont(theme.ui_font(theme.SMALL))
        foot.addWidget(link)
        foot.addStretch(1)
        self.add(foot)
        self.box.setSpacing(28)
        self.add(label(f"FouMacro {__version__}. Free software under the GPL 3.0. Not affiliated with Roblox or Sol's RNG.", "faint", theme.SMALL, wrap=True))
        self.end()
