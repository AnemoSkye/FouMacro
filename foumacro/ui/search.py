"""Finds any setting by its words. Ctrl+K, type, Enter: the page opens with that line lit up."""
from __future__ import annotations

import re
from dataclasses import dataclass

from PySide6.QtCore import QEvent, QPoint, Qt, QTimer
from PySide6.QtWidgets import QLineEdit, QListWidget, QListWidgetItem, QScrollArea, QVBoxLayout, QWidget

from . import theme
from .widgets import Page, Row, Section

MOST = 9
ALSO = {        # what people type for something that is called differently here
    "Rejoin automatically": "reconnect disconnect", "Paste your link": "vip private server", "Practice mode": "dry run test",
    "Get unstuck automatically": "watchdog failsafe stuck freeze", "How hard may it work?": "eco lag fps cpu ram light performance",
    "Strange Controller": "sc cooldown timer", "Biome Randomizer": "br cooldown timer", "For you": "hotkey keybind f1 f2 f3 f4",
    "Move the mouse smoothly": "cursor", "Every hour": "report hourly webhook",
    "Connect your channel": "webhook url address", "Make the help file": "bug report support zip log send problem", "Biomes to keep": "protected exclude skip hold",
}


def plain(text: str) -> str:
    """Lower case, with a space before every word, so ' vip' finds words that begin that way."""
    return " " + re.sub(r"[^\w]+", " ", text.lower())


@dataclass
class Entry:
    title: str
    where: str
    route: str
    about: str = ""
    widget: QWidget | None = None

    def __post_init__(self):
        self._parts = [(plain(self.title), 6), (plain(ALSO.get(self.title, "")), 5), (plain(self.about), 2), (plain(self.where), 1)]

    def score(self, words: list[str]) -> int:
        """0 is no hit: every word has to begin a word of it somewhere. The title counts most."""
        total = 0
        for w in words:
            best = max((points for text, points in self._parts if f" {w}" in text), default=0)
            if not best:
                return 0
            total += best
        return total


class Search(QLineEdit):
    def __init__(self, win):
        super().__init__()
        self.win, self.entries = win, None
        self.setPlaceholderText("Search   Ctrl+K")
        self.setAccessibleName("Find a setting")
        self.setClearButtonEnabled(True)
        self.addAction(theme.icon("search", theme.FAINT, theme.FAINT, 16), QLineEdit.ActionPosition.LeadingPosition)
        self.panel = QWidget(win.centralWidget())
        self.panel.setObjectName("results")
        self.panel.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        box = QVBoxLayout(self.panel)
        box.setContentsMargins(6, 6, 6, 6)
        self.list = QListWidget()
        self.list.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.list.itemClicked.connect(self._open)
        box.addWidget(self.list)
        self.panel.hide()
        self.textChanged.connect(self._look)

    # ---------------------------------------------------------------- what there is
    def index(self) -> list[Entry]:
        """Made when the first letter is typed. Opens every page once, behind the scenes."""
        out = []
        for route, page, where in self.win.every_page():
            out.append(Entry(where.rpartition(", ")[2], where, route))
            for w in page.findChildren(Section):
                if w.name:
                    title = w.name.lstrip("0123456789. ")
                    out.append(Entry(title, where, route, "", w))
            for w in page.findChildren(Row):
                if w.title.text():
                    out.append(Entry(w.title.text(), where, route, f"{w.hint.text()} {w.property('tip') or ''}", w))
        return out

    def hits(self, text: str) -> list[Entry]:
        words = plain(text).split()
        if not words:
            return []
        if self.entries is None:
            self.entries = self.index()
        scored = [(e.score(words), -i, e) for i, e in enumerate(self.entries)]
        seen, out = set(), []
        for s, _, e in sorted(scored, key=lambda q: q[:2], reverse=True):
            if s and (e.title, e.route) not in seen:
                seen.add((e.title, e.route))
                out.append(e)
        return out[:MOST]

    def forget(self) -> None:
        self.entries = None

    # ---------------------------------------------------------------- the list under the field
    def _look(self, text: str) -> None:
        if not text.strip():
            self.panel.hide()
            return
        found = self.hits(text)
        self.list.clear()
        for e in found:
            it = QListWidgetItem(f"{e.title}\n{e.where}")
            it.setData(Qt.ItemDataRole.UserRole, e)
            self.list.addItem(it)
        if not found:
            it = QListWidgetItem("Nothing goes by that name. Try one other word")
            it.setFlags(Qt.ItemFlag.NoItemFlags)
            self.list.addItem(it)
        else:
            self.list.setCurrentRow(0)
        tall = sum(self.list.sizeHintForRow(i) for i in range(self.list.count())) + 18
        self.panel.resize(360, min(tall, 520))
        whole = self.panel.parentWidget()
        at = self.mapTo(whole, QPoint(0, self.height() + 6))
        self.panel.move(min(at.x(), whole.width() - self.panel.width() - 14), at.y())
        self.panel.show()
        self.panel.raise_()

    def _open(self, item) -> None:
        e = item.data(Qt.ItemDataRole.UserRole)
        if e is None:
            return
        self.clear()
        self.panel.hide()
        self.win.go(e.route)
        if e.widget is not None:
            show(e.widget)

    def keyPressEvent(self, e) -> None:
        if self.panel.isVisible() and e.key() in (Qt.Key.Key_Down, Qt.Key.Key_Up):
            n = self.list.count()
            self.list.setCurrentRow((self.list.currentRow() + (1 if e.key() == Qt.Key.Key_Down else -1)) % n)
        elif self.panel.isVisible() and e.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and self.list.currentItem():
            self._open(self.list.currentItem())
        elif e.key() == Qt.Key.Key_Escape:
            self.clear()
            self.clearFocus()
        else:
            super().keyPressEvent(e)

    def event(self, e) -> bool:
        if e.type() == QEvent.Type.FocusOut and hasattr(self, "panel") and not self.panel.underMouse():
            self.panel.hide()
        return super().event(e)


def show(w: QWidget) -> None:
    """Bring a line into view and light it up for a moment."""
    up = w.parentWidget()
    while up is not None and not isinstance(up, QScrollArea):
        if up.isHidden():               # folded away behind a link
            up.show()
        up = up.parentWidget()

    def light(on: bool) -> None:
        try:
            w.setProperty("found", on)
            w.style().unpolish(w)
            w.style().polish(w)
        except RuntimeError:            # the window was rebuilt meanwhile
            pass
    if w.isHidden():
        w.show()
    if isinstance(up, Page):
        QTimer.singleShot(0, lambda: up.ensureWidgetVisible(w, 0, 120))
    light(True)
    QTimer.singleShot(1800, lambda: light(False))
