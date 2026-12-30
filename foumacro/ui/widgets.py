"""The few controls everything is built from, already tied to a setting where that makes sense."""
from __future__ import annotations

import time
from html import escape

from PySide6.QtCore import QPointF, QRect, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QFontMetrics, QKeySequence, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import (
    QAbstractButton,
    QComboBox,
    QDoubleSpinBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLayout,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSpinBox,
    QToolTip,
    QVBoxLayout,
    QWidget,
)

from ..alerts.biomes import hexcolour, pretty
from . import theme


def label(text: str = "", role: str = "", size: float | None = None, bold: bool = False, wrap: bool = False) -> QLabel:
    w = QLabel(text)
    if role:
        w.setProperty("role", role)
    if size or bold:
        w.setFont(theme.ui_font(size or theme.BODY, QFont.Weight.DemiBold if bold else QFont.Weight.Normal))
    w.setWordWrap(wrap)
    w.setTextFormat(Qt.TextFormat.PlainText)
    return w


def restyle(w: QWidget, role: str) -> None:
    if w.property("role") != role:
        w.setProperty("role", role)
        w.style().unpolish(w)
        w.style().polish(w)


def button(text: str, on_click=None, role: str = "", tip: str = "") -> QPushButton:
    b = QPushButton(text)
    if role:
        b.setProperty("role", role)
    if on_click:
        b.clicked.connect(lambda *_: on_click())
    if tip:
        b.setToolTip(tip)
    b.setCursor(Qt.CursorShape.PointingHandCursor)
    return b


class NavButton(QPushButton):
    """A word in a navigation bar. The dot beside it means something behind it is on."""

    def __init__(self, text: str, on_click, role: str = "nav"):
        super().__init__(text)
        self.setProperty("role", role)
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.clicked.connect(lambda *_: on_click())
        self.dot = False

    def sizeHint(self) -> QSize:
        """Wide enough for the bold it turns when it is picked, so nothing moves or gets cut off."""
        s = super().sizeHint()
        bold = QFontMetrics(theme.ui_font(10.5, QFont.Weight.DemiBold)).horizontalAdvance(self.text())
        plain = QFontMetrics(theme.ui_font(10.5)).horizontalAdvance(self.text())
        return QSize(s.width() + max(0, bold - plain if not self.isChecked() else 0) + 4, s.height())

    minimumSizeHint = sizeHint

    def show_dot(self, on: bool) -> None:
        if on != self.dot:
            self.dot = on
            self.setAccessibleDescription("Something here is on" if on else "")
            self.update()

    def paintEvent(self, e) -> None:
        super().paintEvent(e)
        if self.dot:
            p = QPainter(self)
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(theme.ACCENT))
            x = (self.width() + self.fontMetrics().horizontalAdvance(self.text())) / 2 + 5
            p.drawEllipse(QPointF(x, self.height() / 2 - 6), 2.4, 2.4)


class Switch(QAbstractButton):
    """On or off. Space and Enter work, and it has a visible focus ring."""

    def __init__(self, on: bool = False, name: str = ""):
        super().__init__()
        self.setCheckable(True)
        self.setChecked(on)
        self.setAccessibleName(name)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)

    def sizeHint(self) -> QSize:
        return QSize(46, 28)

    def paintEvent(self, _) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.scale(self.width() / 46, self.height() / 28)
        on = self.isChecked()
        p.setOpacity(1 if self.isEnabled() else 0.4)
        p.setPen(QPen(QColor(theme.ACCENT if on else theme.EDGE), 1.4))
        p.setBrush(QColor(theme.ACCENT if on else theme.PANEL))
        p.drawRoundedRect(QRectF(3, 4, 40, 20), 10, 10)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(theme.INK if on else theme.DIM))
        p.drawEllipse(QRectF(26 if on else 6, 7, 14, 14))
        if self.hasFocus():
            p.setPen(QPen(QColor("#ffffff"), 1.2))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(QRectF(0.7, 1.7, 44.6, 24.6), 12.3, 12.3)


class MenuRow(QWidget):
    """A line of the menu on the left: the name opens the page, the switch turns the task on or off."""

    def __init__(self, title: str, on_click, switch_key: str = "", on_switch=None):
        super().__init__()
        self.switch_key = switch_key
        self.setObjectName("menurow")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 8 if switch_key else 0, 0)
        row.setSpacing(2)
        self.name = button(title, on_click, "menu")
        self.name.setCheckable(True)
        self.name.clicked.connect(lambda: self.setChecked(self._open))     # a second click doesn't let go of it
        row.addWidget(self.name, 1)
        self.box, self._open = None, False
        if switch_key:
            self.box = Switch(False, f"{title}: on or off")
            self.box.setFixedSize(34, 20)
            self.box.toggled.connect(on_switch)
            row.addWidget(self.box)

    def text(self) -> str:
        return self.name.text()

    def click(self) -> None:
        self.name.click()

    def isChecked(self) -> bool:
        return self._open

    def setChecked(self, on: bool) -> None:
        self._open = on
        self.name.setChecked(on)
        if self.property("open") != on:
            self.setProperty("open", on)
            self.style().unpolish(self)
            self.style().polish(self)

    def show_on(self, on: bool) -> None:
        if self.box.isChecked() != on:
            self.box.blockSignals(True)
            self.box.setChecked(on)
            self.box.blockSignals(False)
            self.box.update()


class Combo(QComboBox):
    """A drop-down that draws its own arrow and never changes when the page is scrolled past it."""

    def __init__(self, options=(), current=None):
        super().__init__()
        for o in options:
            self.addItem(o[1], o[0]) if isinstance(o, tuple) else self.addItem(o, o)
        if current is not None:
            self.pick(current)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def pick(self, value) -> None:
        i = self.findData(value)
        if i >= 0:
            self.setCurrentIndex(i)

    def wheelEvent(self, e) -> None:
        e.ignore()

    def paintEvent(self, e) -> None:
        super().paintEvent(e)
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(QPen(QColor(theme.DIM), 1.4))
        x, y = self.width() - 15, self.height() / 2 - 1.5
        p.drawPolyline(QPolygonF([QPointF(x - 4, y), QPointF(x, y + 4), QPointF(x + 4, y)]))


class _NoWheel:
    def wheelEvent(self, e) -> None:
        e.ignore()


class Spin(_NoWheel, QSpinBox):
    pass


class DSpin(_NoWheel, QDoubleSpinBox):
    pass


class Section(QWidget):
    """A titled group of rows. Space and the title hold it together, there is no box around it."""

    def __init__(self, title: str = "", hint: str = "", right: QWidget | None = None):
        super().__init__()
        self.setObjectName("card")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        self.name = title
        self.box = QVBoxLayout(self)
        self.box.setContentsMargins(0, 0, 0, 0)
        self.box.setSpacing(0)
        self._rows, self._other = 0, False      # rows so far, and whether something else came before them
        if title:
            top = QHBoxLayout()
            top.setContentsMargins(0, 0, 0, 2)
            top.addWidget(label(title, size=theme.HEAD, bold=True))
            top.addStretch(1)
            if right:
                top.addWidget(right)
            self.box.addLayout(top)
        if hint:
            h = label(hint, "dim", wrap=True)
            h.setContentsMargins(0, 2, 0, 5)
            self.box.addWidget(h)

    def add(self, w: QWidget | QLayout, gap: int = 0) -> None:
        self._other = True
        if gap:
            self.box.addSpacing(gap)
        if isinstance(w, QHBoxLayout) and w.spacing() <= 0:     # it would take the section's own spacing, which is none
            w.setSpacing(8)
        self.box.addLayout(w) if isinstance(w, QLayout) else self.box.addWidget(w)

    def row(self, title: str, hint: str = "", *controls: QWidget, tip: str = "") -> "Row":
        if not self._rows and self._other:
            self.box.addSpacing(10)
        if self._rows or self.name:
            self.box.addWidget(rule())
        self._rows += 1
        r = Row(title, hint, *controls, tip=tip)
        self.box.addWidget(r)
        return r


def rule() -> QFrame:
    f = QFrame()
    f.setFixedHeight(1)
    f.setStyleSheet(f"background: {theme.mix(theme.GROUND, theme.LINE, 0.75)}; border: 0;")
    return f


class About(QPushButton):
    """A question mark that explains the setting beside it, when pointed at, tabbed to or clicked."""

    def __init__(self, text: str, name: str = ""):
        super().__init__("?")
        self.text_ = text
        self.setProperty("role", "about")
        self.setProperty("tip", text)
        self.setAccessibleName(f"About {name}" if name else "What this is")
        self.setAccessibleDescription(text)
        self.setFixedSize(16, 16)
        self.setCursor(Qt.CursorShape.WhatsThisCursor)
        self.clicked.connect(lambda *_: self.explain())

    def explain(self) -> None:
        show_tip(self, self.text_)

    def enterEvent(self, e) -> None:
        super().enterEvent(e)
        self.explain()


def show_tip(w: QWidget, text: str) -> None:
    """The words in a small box under the widget, broken into lines that are easy to read."""
    QToolTip.showText(w.mapToGlobal(w.rect().bottomLeft()), f"<div style='width: 300px'>{escape(text)}</div>", w, w.rect(), 20000)


class Row(QWidget):
    """A setting: what it is, one line about it, and its control. `tip` is behind the small question mark."""

    def __init__(self, title: str, hint: str = "", *controls: QWidget, tip: str = ""):
        super().__init__()
        self.setObjectName("row")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        box = QHBoxLayout(self)
        box.setContentsMargins(0, 10, 0, 10)
        box.setSpacing(12)
        words = QVBoxLayout()
        words.setSpacing(3)
        self.title = label(title, wrap=not tip)
        self.about = About(tip, title) if tip else None
        if tip:
            line = QHBoxLayout()
            line.setSpacing(8)
            line.addWidget(self.title)
            line.addWidget(self.about, 0, Qt.AlignmentFlag.AlignVCenter)
            line.addStretch(1)
            words.addLayout(line)
        else:
            words.addWidget(self.title)
        self.hint = label(hint, "dim", theme.SMALL, wrap=True)
        if not hint:                    # never setVisible(True) here: without a parent it would open as a window
            self.hint.hide()
        words.addWidget(self.hint)
        box.addLayout(words, 1)
        for c in controls:
            box.addWidget(c, 0, Qt.AlignmentFlag.AlignVCenter)
            if not c.accessibleName():
                c.setAccessibleName(title)
        if tip:
            self.setProperty("tip", tip)

    def say(self, text: str, role: str = "dim") -> None:
        self.hint.setText(text)
        self.hint.setVisible(bool(text))
        restyle(self.hint, role)


PILLS = {"good": theme.GOOD, "warn": theme.WARN, "bad": theme.BAD, "on": theme.ACCENT, "off": theme.DIM}


class Pill(QLabel):
    """A short status. The words say it, the colour only helps."""

    def __init__(self, text: str = "", role: str = "off"):
        super().__init__()
        self.setFont(theme.ui_font(9.75, QFont.Weight.DemiBold))
        self.setTextFormat(Qt.TextFormat.PlainText)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self._now = None
        self.show_state(text, role)

    def show_state(self, text: str, role: str = "off") -> None:
        if (text, role) == self._now:
            return
        self._now = (text, role)
        c = PILLS[role]
        self.setText(text)
        self.setStyleSheet(f"color: {c};")
        self.adjustSize()


class Mark(QWidget):
    """Done, still to do, or needs a look. Shape and colour both say it, so it reads without colour too."""

    def __init__(self, state: str = "todo"):
        super().__init__()
        self.state = state                      # done, todo or look
        self.setFixedSize(24, 24)

    def show_state(self, state: str) -> None:
        if state != self.state:
            self.state = state
            self.update()

    def paintEvent(self, _) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        ring = QRectF(2, 2, 20, 20)
        ink = QPen(QColor(theme.INK), 2.2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
        if self.state == "todo":
            p.setPen(QPen(QColor(theme.FAINT), 1.6))
            p.drawEllipse(ring)
            return
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(theme.GOOD if self.state == "done" else theme.WARN))
        p.drawEllipse(ring)
        p.setPen(ink)
        if self.state == "done":
            p.drawPolyline(QPolygonF([QPointF(7.5, 12.5), QPointF(10.8, 15.8), QPointF(16.6, 8.8)]))
        else:
            p.drawLine(QPointF(12, 7), QPointF(12, 13))
            p.drawPoint(QPointF(12, 16.8))


class Note(QWidget):
    """A tip that belongs to what is beside it."""

    def __init__(self, text: str, title: str = "Tip"):
        super().__init__()
        self.setObjectName("note")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        box = QHBoxLayout(self)
        box.setContentsMargins(14, 11, 14, 11)
        box.setSpacing(12)
        box.addWidget(label(title, "accent", bold=True), 0, Qt.AlignmentFlag.AlignTop)
        self.text = label(text, wrap=True)
        box.addWidget(self.text, 1)


class Choice(QPushButton):
    """One of a few big answers: a name, and what you get."""

    def __init__(self, title: str, about: str, on_click):
        super().__init__()
        self.setProperty("role", "choice")
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAccessibleName(f"{title}. {about}")
        self.clicked.connect(lambda *_: on_click())
        box = QVBoxLayout(self)
        box.setContentsMargins(16, 13, 16, 14)
        box.setSpacing(4)
        for w in (label(title, size=11.5, bold=True, wrap=True), label(about, "dim", theme.SMALL, wrap=True)):
            w.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
            box.addWidget(w)
        box.addStretch(1)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)

    def sizeHint(self) -> QSize:
        return QSize(180, self.layout().heightForWidth(max(180, self.width())))

    minimumSizeHint = sizeHint

    def resizeEvent(self, e) -> None:
        super().resizeEvent(e)
        self.updateGeometry()


class Flow(QLayout):
    """Left to right, wrapping like words."""

    def __init__(self, gap: int = 7):
        super().__init__()
        self._items, self._gap = [], gap
        self.setContentsMargins(0, 0, 0, 0)

    def addItem(self, item) -> None:
        self._items.append(item)

    def count(self) -> int:
        return len(self._items)

    def itemAt(self, i):
        return self._items[i] if 0 <= i < len(self._items) else None

    def takeAt(self, i):
        return self._items.pop(i) if 0 <= i < len(self._items) else None

    def hasHeightForWidth(self) -> bool:
        return True

    def heightForWidth(self, w: int) -> int:
        return self._lay(QRect(0, 0, w, 0), False)

    def setGeometry(self, r: QRect) -> None:
        super().setGeometry(r)
        self._lay(r, True)

    def sizeHint(self) -> QSize:
        return self.minimumSize()

    def minimumSize(self) -> QSize:
        out = QSize()
        for i in self._items:
            out = out.expandedTo(i.minimumSize())
        return out

    def _lay(self, r: QRect, do: bool) -> int:
        x, y, tall = r.x(), r.y(), 0
        for i in self._items:
            s = i.sizeHint()
            if x + s.width() > r.right() + 1 and tall:
                x, y, tall = r.x(), y + tall + self._gap, 0
            if do:
                i.setGeometry(QRect(x, y, s.width(), s.height()))
            x, tall = x + s.width() + self._gap, max(tall, s.height())
        return y + tall - r.y()


class Lines(QVBoxLayout):
    """Rows of a name and a value that are only made again when something in them changed."""

    def __init__(self, gap: int = 7):
        super().__init__()
        self.setSpacing(gap)
        self._rows = None

    def show_rows(self, rows: list, empty: str = "") -> None:
        """Each row is (name, value) or (name, value, role)."""
        if rows == self._rows:
            return
        self._rows = rows
        clear(self)
        for name, value, *role in rows:
            line = QHBoxLayout()
            line.setSpacing(10)
            line.addWidget(label(name, "dim", wrap=True), 1)
            line.addWidget(Pill(value, role[0][1:]) if role and role[0].startswith("*") else label(value, *role), 0, Qt.AlignmentFlag.AlignTop)
            self.addLayout(line)
        if not rows and empty:
            self.addWidget(label(empty, "faint", wrap=True))


class Chips(QWidget):
    """Pick any number from a set."""

    changed = Signal(list)

    def __init__(self, options, picked=(), dots=None):
        super().__init__()
        flow = Flow()
        self.setLayout(flow)
        self.buttons = {}
        for o in options:
            value, text = o if isinstance(o, tuple) else (o, o)
            b = button(text, role="chip")
            b.setCheckable(True)
            b.setChecked(value in picked)
            if dots:
                b.setIcon(dot_icon(dots(value)))
            b.toggled.connect(lambda *_: self.changed.emit(self.picked()))
            self.buttons[value] = b
            flow.addWidget(b)
        p = QSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)
        p.setHeightForWidth(True)
        self.setSizePolicy(p)

    def show_picked(self, values) -> None:
        for v, b in self.buttons.items():
            b.blockSignals(True)
            b.setChecked(v in values)
            b.blockSignals(False)

    def picked(self) -> list:
        return [v for v, b in self.buttons.items() if b.isChecked()]


def dot_icon(colour: str):
    from PySide6.QtGui import QIcon, QPixmap
    pix = QPixmap(20, 20)
    pix.fill(Qt.GlobalColor.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(colour))
    p.drawEllipse(3, 3, 14, 14)
    p.end()
    pix.setDevicePixelRatio(2)
    return QIcon(pix)


class Tabs(QWidget):
    """One of several, as underlined words."""

    changed = Signal(str)

    def __init__(self, names, current: str = ""):
        super().__init__()
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(0)
        self.buttons = {}
        for n in names:
            b = NavButton(n, lambda n=n: self.pick(n), "tab")
            self.buttons[n] = b
            row.addWidget(b)
        row.addStretch(1)
        self.current = ""
        self.pick(current or names[0], quiet=True)

    def pick(self, name: str, quiet: bool = False) -> None:
        self.current = name
        for n, b in self.buttons.items():
            b.setChecked(n == name)
        if not quiet:
            self.changed.emit(name)


class Page(QScrollArea):
    """A scrolling page. `line` says in one sentence what it is for."""

    WIDE = 960

    def __init__(self, title: str = "", line: str = ""):
        super().__init__()
        self.setWidgetResizable(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        body = QWidget()
        body.setObjectName("page")
        self.setWidget(body)
        outer = QHBoxLayout(body)                   # one column, in line with the header, never wider than is easy to read
        outer.setContentsMargins(32, 26, 32, 36)
        inner = QWidget()
        inner.setMaximumWidth(self.WIDE)
        outer.addWidget(inner, 1000)
        outer.addStretch(1)
        self.box = QVBoxLayout(inner)
        self.box.setContentsMargins(0, 0, 0, 0)
        self.box.setSpacing(32)
        if title:
            head = QVBoxLayout()
            head.setSpacing(3)
            self.heading = label(title, size=theme.TITLE, bold=True)
            head.addWidget(self.heading)
            if line:
                head.addWidget(label(line, "dim", wrap=True))
            self.box.addLayout(head)

    def add(self, w, stretch: int = 0):
        self.box.addLayout(w, stretch) if isinstance(w, QLayout) else self.box.addWidget(w, stretch)
        return w

    def end(self) -> None:
        self.box.addStretch(1)


# ------------------------------------------------------------------------------------------------ tied to a setting
class Bound:
    """Makes controls that read and write one setting."""

    def __init__(self, cfg):
        self.cfg = cfg

    def switch(self, key: str, name: str = "") -> Switch:
        w = Switch(bool(self.cfg.get(key)), name)
        w.toggled.connect(lambda on: self.cfg.set(key, bool(on)))
        self._follow(w, key, lambda v: w.setChecked(bool(v)))
        return w

    def number(self, key: str, low: int, high: int, suffix: str = "", width: int = 92) -> Spin:
        w = Spin()
        w.setRange(low, high)
        w.setSuffix(f" {suffix}" if suffix else "")
        w.setValue(int(self.cfg.get(key)))
        w.setGroupSeparatorShown(high >= 100_000)
        w.setFixedWidth(width)
        w.setAlignment(Qt.AlignmentFlag.AlignCenter)
        w.valueChanged.connect(lambda v: self.cfg.set(key, int(v)))
        self._follow(w, key, lambda v: w.setValue(int(v)))
        return w

    def text(self, key: str, placeholder: str = "", width: int = 240) -> QLineEdit:
        w = QLineEdit(str(self.cfg.get(key)))
        w.setPlaceholderText(placeholder)
        w.setFixedWidth(width) if width else None
        w.editingFinished.connect(lambda: self.cfg.set(key, w.text().strip()))
        self._follow(w, key, lambda v: w.setText(str(v)) if not w.hasFocus() else None)
        return w

    def combo(self, key: str, options, width: int = 0) -> Combo:
        w = Combo(options, self.cfg.get(key))
        if width:
            w.setFixedWidth(width)
        w.currentIndexChanged.connect(lambda _: self.cfg.set(key, w.currentData()))
        self._follow(w, key, w.pick)
        return w

    def chips(self, key: str, options, dots=None) -> Chips:
        w = Chips(options, self.cfg.get(key), dots)
        w.changed.connect(lambda picked: self.cfg.set(key, picked))
        self._follow(w, key, w.show_picked)
        return w

    def _follow(self, w: QWidget, key: str, show) -> None:
        """Keep the control right when a preset, profile or another page changes the setting."""
        def changed(k, _v):
            if k in (key, "*"):
                try:
                    w.blockSignals(True)
                    show(self.cfg.get(key))
                    w.blockSignals(False)
                    w.update()
                except RuntimeError:            # the control has been deleted
                    self.cfg.off_change(changed)
        self.cfg.on_change(changed)


class Amounts(QWidget):
    """A list of names, each with an amount: {name: number, or None for all}."""

    changed = Signal(dict)

    def __init__(self, options, values: dict, empty: str, allow_all: bool = True, most: int = 100_000):
        super().__init__()
        self.values, self.empty, self.allow_all, self.most = dict(values), empty, allow_all, most
        box = QVBoxLayout(self)
        box.setContentsMargins(0, 8, 0, 4)
        box.setSpacing(6)
        top = QHBoxLayout()
        self.pick = Combo(options)
        self.pick.setMinimumWidth(210)
        top.addWidget(self.pick)
        top.addWidget(button("Add", self._add))
        top.addStretch(1)
        box.addLayout(top)
        self.list = QVBoxLayout()
        self.list.setSpacing(2)
        box.addLayout(self.list)
        self._draw()

    def _add(self) -> None:
        name = self.pick.currentData()
        if name and name not in self.values:
            self.values[name] = None if self.allow_all else 1
            self._draw()
            self.changed.emit(dict(self.values))

    def _drop(self, name: str) -> None:
        self.values.pop(name, None)
        self._draw()
        self.changed.emit(dict(self.values))

    def _set(self, name: str, n: int) -> None:
        self.values[name] = n if n > 0 else None
        self.changed.emit(dict(self.values))

    def _draw(self) -> None:
        clear(self.list)
        if not self.values:
            self.list.addWidget(label(self.empty, "faint"))
        for name, n in self.values.items():
            row = QWidget()
            line = QHBoxLayout(row)
            line.setContentsMargins(0, 2, 0, 2)
            line.addWidget(label(name), 1)
            spin = Spin()
            spin.setRange(0 if self.allow_all else 1, self.most)
            if self.allow_all:
                spin.setSpecialValueText("all")
            spin.setValue(int(n or 0))
            spin.setFixedWidth(80)
            spin.setAlignment(Qt.AlignmentFlag.AlignCenter)
            spin.setAccessibleName(f"Amount of {name}")
            spin.valueChanged.connect(lambda v, name=name: self._set(name, v))
            line.addWidget(spin)
            line.addWidget(button("Remove", lambda name=name: self._drop(name), "quiet"))
            self.list.addWidget(row)


def clear(layout: QLayout) -> None:
    while layout.count():
        item = layout.takeAt(0)
        w = item.widget()
        if w is not None:
            w.hide()
            w.deleteLater()
        elif item.layout():
            clear(item.layout())


class KeyButton(QPushButton):
    """Click it, then press the key."""

    picked = Signal(str)
    listening = Signal(bool)

    def __init__(self, key: str, combos: bool = False):
        super().__init__(key)
        self.key, self.combos, self._on = key, combos, False
        self.setFixedWidth(130 if combos else 92)
        self.clicked.connect(self._listen)

    def _listen(self) -> None:
        self._on = True
        self.setText("Press a key")
        self.setFocus()
        self.listening.emit(True)

    def _end(self, key: str | None) -> None:
        self._on = False
        if key:
            self.key = key
            self.picked.emit(key)
        self.setText(self.key)
        self.listening.emit(False)

    def focusOutEvent(self, e) -> None:
        if self._on:
            self._end(None)
        super().focusOutEvent(e)

    def keyPressEvent(self, e) -> None:
        if not self._on:
            return super().keyPressEvent(e)
        k = e.key()
        if k in (Qt.Key.Key_Control, Qt.Key.Key_Shift, Qt.Key.Key_Alt, Qt.Key.Key_Meta):
            return None
        name = "Space" if k == Qt.Key.Key_Space else QKeySequence(k).toString()
        from ..input.keys import VK, canon
        try:
            if canon(name) not in VK:
                raise ValueError(name)
        except ValueError:
            return self._end(None)
        if self.combos:
            m = e.modifiers()
            mods = [n for f, n in ((Qt.KeyboardModifier.MetaModifier, "Win"), (Qt.KeyboardModifier.ControlModifier, "Ctrl"),
                                   (Qt.KeyboardModifier.AltModifier, "Alt"), (Qt.KeyboardModifier.ShiftModifier, "Shift"))
                    if m & f]
            name = "+".join(mods + [name])
        return self._end(name)


class BiomeStrip(QWidget):
    """The last hours as one band, each stretch in its biome's colour. Hover to see what was when."""

    def __init__(self, hours: float = 3.0):
        super().__init__()
        self.hours, self.rows, self.now = hours, [], time.time()
        self.setMinimumHeight(74)
        self.setMouseTracking(True)
        self.setAccessibleName("Biomes over the last hours")

    def show_rows(self, rows: list, now: float) -> None:
        self.rows, self.now = rows, now
        self.update()

    def _spans(self):
        """(from, to, name) in seconds before now, oldest first."""
        full = self.hours * 3600
        for i, (t, name) in enumerate(self.rows):
            end = self.rows[i + 1][0] if i + 1 < len(self.rows) else self.now
            a, b = min(full, self.now - t), max(0.0, self.now - end)
            if a > b:
                yield a, b, name

    def paintEvent(self, _) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h, full = self.width(), self.height() - 24, self.hours * 3600
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(theme.FIELD))
        p.drawRect(QRectF(0, 0, w, h))
        x = lambda ago: w * (1 - ago / full)
        spans = list(self._spans())
        for a, b, name in spans:
            c = QColor(hexcolour(name))
            left, right = x(a), x(b)
            p.setBrush(c)
            p.setOpacity(1.0 if b == 0 else 0.62)
            p.drawRect(QRectF(left, 0, max(1.5, right - left - 1), h))
            p.setOpacity(1)
            text = pretty(name)
            shown = QColor(theme.mix(theme.GROUND, hexcolour(name), 1.0 if b == 0 else 0.62))
            m = QFontMetrics(p.font())
            if right - left > m.horizontalAdvance(text) + 16:
                light = 0.299 * shown.red() + 0.587 * shown.green() + 0.114 * shown.blue()
                p.setPen(QColor("#101217" if light > 118 else "#ffffff"))
                p.drawText(QRectF(left + 8, 0, right - left - 10, h), int(Qt.AlignmentFlag.AlignVCenter), text)
                p.setPen(Qt.PenStyle.NoPen)
        p.setPen(QColor(theme.FAINT))
        steps = int(self.hours)
        for i in range(steps + 1):
            text = "now" if i == steps else f"{steps - i} h ago"
            place = QRectF(w * i / steps - 40, h + 3, 80, 20)
            align = Qt.AlignmentFlag.AlignHCenter
            if i == 0:
                place, align = QRectF(0, h + 3, 80, 20), Qt.AlignmentFlag.AlignLeft
            elif i == steps:
                place, align = QRectF(w - 80, h + 3, 80, 20), Qt.AlignmentFlag.AlignRight
            p.drawText(place, int(align), text)
        if not spans:
            p.drawText(QRectF(0, 0, w, h), int(Qt.AlignmentFlag.AlignCenter), "The biomes you see will show up here")

    def mouseMoveEvent(self, e) -> None:
        ago = (1 - e.position().x() / max(1, self.width())) * self.hours * 3600
        hit = next((s for s in self._spans() if s[1] <= ago <= s[0]), None)
        self.setToolTip(f"{pretty(hit[2])}, {time.strftime('%H:%M', time.localtime(self.now - hit[0]))} to "
                        f"{'now' if hit[1] == 0 else time.strftime('%H:%M', time.localtime(self.now - hit[1]))}" if hit else "")


class Meter(QWidget):
    """A thin bar that empties."""

    def __init__(self):
        super().__init__()
        self.part, self.colour = 0.0, theme.DIM
        self.setFixedHeight(3)

    def show_part(self, part: float, colour: str) -> None:
        self.part, self.colour = min(1.0, max(0.0, part)), colour
        self.update()

    def paintEvent(self, _) -> None:
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(theme.LINE))
        p.fillRect(QRectF(0, 0, self.width() * self.part, self.height()), QColor(self.colour))


def ago(seconds: float) -> str:
    s = int(max(0, seconds))
    if s < 60:
        return f"{s} s"
    if s < 3600:
        return f"{s // 60} min"
    return f"{s // 3600} h {s % 3600 // 60:02d} min"


def clock_text(seconds: float) -> str:
    s = int(max(0, seconds))
    return f"{s // 3600}:{s % 3600 // 60:02d}:{s % 60:02d}"
