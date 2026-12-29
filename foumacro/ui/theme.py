"""Colours, type and the style sheet: a night sky with the moon as the one bright colour. Moon yellow always means
"on" or "press this"; everything else stays quiet. The glass look is only flat colours and thin borders: nothing is blurred or
seen through, so drawing it costs next to nothing."""
from __future__ import annotations

import functools
import sys

from PySide6.QtCore import QByteArray, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QFontDatabase, QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

from ..vision.roi import DATA

GROUND, PANEL, RAISED, FIELD, LINE = "#141829", "#1d233b", "#2a3352", "#10142a", "#364062"
EDGE = "#333d60"             # the thin bright border around glass
TEXT, DIM, FAINT = "#f2f4fb", "#b9c1d9", "#8f99b8"
MOON, MOON_LIGHT = "#f5d47f", "#ffe5a3"
GOOD, WARN, BAD = "#7fd8a6", "#f3b562", "#ff8f85"


CJK = ["Yu Gothic UI", "Meiryo", "Microsoft YaHei UI"] if sys.platform == "win32" else []


@functools.cache
def _family() -> str:
    """Atkinson Hyperlegible Next, drawn so that letters can't be mistaken for each other. Comes with the app."""
    name = ""
    for f in sorted((DATA / "fonts").glob("*.ttf")):
        got = QFontDatabase.applicationFontFamilies(QFontDatabase.addApplicationFont(str(f)))
        name = got[0] if got else name
    return name or QFont().defaultFamily()


def ui_font(size: float = 10.5, weight=QFont.Weight.Normal) -> QFont:
    f = QFont()
    f.setFamilies([_family(), *CJK])        # named, or Windows searches every font for the Japanese concert names
    f.setPointSizeF(size)
    f.setWeight(weight)
    return f


SHEET = f"""
* {{ color: {TEXT}; }}
QMainWindow, QDialog, #body {{ background: {GROUND}; }}
#page {{ background: qlineargradient(x1:0, y1:0, x2:0.35, y2:1, stop:0 #1a203a, stop:0.55 {GROUND}, stop:1 #121526); }}
#menu {{ background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #1b2140, stop:1 #0f1325); border-right: 1px solid {EDGE}; }}
#jobs {{ background: #161b30; border-right: 1px solid {EDGE}; }}
#drawer {{ background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #1b2140, stop:1 #12162a); border-left: 1px solid {EDGE}; }}
#card {{ background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #222945, stop:0.12 {PANEL}, stop:1 #1a2036); border: 1px solid {EDGE};
  border-radius: 12px; }}
#card[found="true"] {{ border: 1px solid {MOON}; }}
#row[found="true"] {{ background: #3a3a44; border-radius: 8px; }}
#results {{ background: #1f2643; border: 1px solid #55618f; border-radius: 10px; }}
#rule {{ background: {LINE}; }}
#menurow {{ border-radius: 8px; }}
#menurow:hover {{ background: {PANEL}; }}
#menurow[open="true"] {{ background: #333e66; }}
#subnav {{ background: {PANEL}; }}
#tips {{ background: {FIELD}; border-top: 1px solid {LINE}; }}
#panel {{ background: #181d33; border: 1px solid {EDGE}; border-radius: 12px; }}
#note {{ background: {RAISED}; border-radius: 8px; }}
QScrollArea {{ background: transparent; border: 0; }}
QScrollArea > QWidget > QWidget {{ background: transparent; }}
QToolTip {{ background: {RAISED}; border: 1px solid {LINE}; padding: 6px 8px; }}
QLabel[role="dim"] {{ color: {DIM}; }}
QLabel[role="faint"] {{ color: {FAINT}; }}
QLabel[role="good"] {{ color: {GOOD}; }}
QLabel[role="warn"] {{ color: {WARN}; }}
QLabel[role="bad"] {{ color: {BAD}; }}
QLabel[role="moon"] {{ color: {MOON}; }}

QPushButton {{ outline: 0; background: {RAISED}; border: 1px solid {LINE}; border-radius: 8px; padding: 7px 14px; }}
QPushButton:hover {{ background: #35406a; }}
QPushButton:pressed {{ background: {FIELD}; }}
QPushButton:disabled {{ color: {FAINT}; background: transparent; }}
QPushButton:focus {{ border: 1px solid {MOON}; }}
QPushButton[role="main"] {{ background: {MOON}; color: #1b1f30; border: 2px solid {MOON}; border-radius: 10px;
  font-weight: 700; font-size: 13pt; padding: 9px 22px; }}
QPushButton[role="main"][low="true"] {{ font-size: 10.5pt; border-radius: 8px; padding: 5px 20px; }}
QPushButton[role="main"]:hover {{ background: {MOON_LIGHT}; border-color: {MOON_LIGHT}; }}
QPushButton[role="main"]:focus {{ border: 2px solid #ffffff; }}
QPushButton[role="main"]:disabled {{ background: {RAISED}; color: {FAINT}; border-color: {LINE}; }}
QPushButton[role="sky"] {{ background: rgba(18, 22, 38, 190); border: 1px solid rgba(255, 255, 255, 70); }}
QPushButton[role="sky"]:hover {{ background: rgba(18, 22, 38, 235); }}
QPushButton[role="sky"]:focus {{ border: 1px solid #ffffff; }}
QPushButton[role="sky"]:disabled {{ color: {FAINT}; border-color: rgba(255, 255, 255, 30); }}
QPushButton[role="danger"] {{ background: rgba(18, 22, 38, 190); border: 1px solid rgba(255, 143, 133, 150); color: {BAD}; }}
QPushButton[role="danger"]:hover {{ background: #4a2432; }}
QPushButton[role="danger"]:focus {{ border: 1px solid #ffffff; }}
QPushButton[role="run"] {{ background: rgba(18, 22, 38, 190); border: 2px solid rgba(255, 255, 255, 70); border-radius: 10px;
  font-weight: 600; font-size: 11.5pt; padding: 9px 12px; }}
QPushButton[role="run"][low="true"] {{ font-size: 10.5pt; border-radius: 8px; padding: 6px 8px; }}
QPushButton[role="run"]:hover {{ background: rgba(18, 22, 38, 235); }}
QPushButton[role="run"]:focus {{ border-color: #ffffff; }}
QPushButton[role="run"]:disabled {{ color: {FAINT}; border-color: rgba(255, 255, 255, 26); background: rgba(18, 22, 38, 130); }}
QPushButton[role="run"][next="true"] {{ background: {MOON}; color: #1b1f30; border-color: {MOON}; }}
QPushButton[role="run"][next="true"]:hover {{ background: {MOON_LIGHT}; border-color: {MOON_LIGHT}; }}
QPushButton[role="quiet"] {{ background: transparent; border: 1px solid transparent; color: {DIM}; padding: 6px 9px; }}
QPushButton[role="quiet"]:hover {{ color: {TEXT}; background: {RAISED}; }}
QPushButton[role="quiet"]:disabled {{ color: #5d6789; }}
QPushButton[role="quiet"]:focus {{ border: 1px solid {MOON}; }}
QPushButton[role="link"] {{ background: transparent; border: 0; color: {MOON}; padding: 3px 0; text-align: left; }}
QPushButton[role="link"]:hover, QPushButton[role="link"]:focus {{ color: {MOON_LIGHT}; text-decoration: underline; }}

QPushButton[role="menu"] {{ background: transparent; border: 1px solid transparent; border-radius: 8px; padding: 6px 9px;
  text-align: left; color: {DIM}; }}
QPushButton[role="menu"]:hover {{ color: {TEXT}; }}
QPushButton[role="menu"]:focus {{ color: {TEXT}; border: 1px solid {MOON}; }}
QPushButton[role="menu"]:checked {{ color: {TEXT}; font-weight: 600; }}
QPushButton[role="rail"] {{ background: transparent; border: 1px solid transparent; border-radius: 10px; padding: 10px 11px;
  text-align: left; color: {DIM}; }}
QPushButton[role="rail"]:hover {{ color: {TEXT}; background: rgba(255, 255, 255, 14); }}
QPushButton[role="rail"]:focus {{ border: 1px solid {MOON}; }}
QPushButton[role="rail"]:checked {{ color: {TEXT}; font-weight: 600; background: #303a61; border: 1px solid #56639a; }}
QPushButton[role="tab"] {{ background: transparent; border: 0; border-radius: 7px; padding: 6px 12px; margin: 6px 0; color: {DIM}; }}
QPushButton[role="tab"]:hover, QPushButton[role="tab"]:focus {{ color: {TEXT}; background: {RAISED}; }}
QPushButton[role="tab"]:checked {{ color: {TEXT}; background: #3a4570; font-weight: 600; }}
QPushButton[role="choice"] {{ background: #181d33; border: 2px solid {EDGE}; border-radius: 12px; }}
QPushButton[role="choice"]:hover {{ background: {RAISED}; border-color: #55618f; }}
QPushButton[role="choice"]:focus {{ border: 2px solid {DIM}; }}
QPushButton[role="choice"]:checked {{ border: 2px solid {MOON}; }}
QPushButton[role="chip"] {{ background: transparent; border: 1px solid {LINE}; border-radius: 14px; padding: 4px 11px;
  color: {DIM}; }}
QPushButton[role="chip"]:hover {{ color: {TEXT}; border-color: {FAINT}; }}
QPushButton[role="chip"]:focus {{ color: {TEXT}; border-color: #ffffff; }}
QPushButton[role="chip"]:checked {{ background: #4a4636; color: {MOON_LIGHT}; border-color: {MOON}; }}

QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox, QPlainTextEdit, QTextEdit {{ background: {FIELD}; border: 1px solid {LINE};
  border-radius: 8px; padding: 7px 9px; selection-background-color: #4d5a8c; }}
QLineEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus, QComboBox:focus, QTextEdit:focus {{ border: 1px solid {MOON}; }}
QLineEdit:disabled, QSpinBox:disabled {{ color: {FAINT}; }}
QSpinBox::up-button, QSpinBox::down-button, QDoubleSpinBox::up-button, QDoubleSpinBox::down-button {{ width: 0; border: 0; }}
QComboBox::drop-down {{ border: 0; width: 22px; }}
QComboBox::down-arrow {{ image: none; }}
QComboBox QAbstractItemView {{ background: {RAISED}; border: 1px solid {LINE}; selection-background-color: #46528a;
  outline: 0; padding: 4px; }}
QMenu {{ background: {RAISED}; border: 1px solid {LINE}; padding: 6px; }}
QMenu::item {{ padding: 7px 18px; border-radius: 6px; }}
QMenu::item:selected {{ background: #46528a; }}
QMenu::separator {{ height: 1px; background: {LINE}; margin: 5px 8px; }}
QListWidget {{ background: transparent; border: 0; outline: 0; }}
QListWidget::item {{ padding: 7px 10px; border-radius: 7px; }}
QListWidget::item:selected {{ background: #3a4676; }}
QTreeWidget {{ background: transparent; border: 0; outline: 0; }}
QTreeWidget::item {{ padding: 5px 4px; border-radius: 4px; }}
QTreeWidget::item:hover {{ background: {PANEL}; }}
QTreeWidget::item:selected {{ background: {RAISED}; color: {TEXT}; }}
QTreeWidget::branch:selected, QTreeWidget::branch:hover {{ background: transparent; }}
QSlider::groove:horizontal {{ height: 4px; background: {LINE}; border-radius: 2px; }}
QSlider::sub-page:horizontal {{ background: {MOON}; border-radius: 2px; }}
QSlider::handle:horizontal {{ width: 16px; height: 16px; margin: -6px 0; border-radius: 8px; background: {TEXT}; }}
QScrollBar:vertical {{ width: 12px; background: transparent; margin: 2px; }}
QScrollBar::handle:vertical {{ background: {LINE}; border-radius: 4px; min-height: 30px; }}
QScrollBar::handle:vertical:hover {{ background: {FAINT}; }}
QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; height: 0; }}
QScrollBar:horizontal {{ height: 0; }}
"""


def app_icon(size: int = 32) -> QIcon:
    """A moon over the horizon."""
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32"><rect width="32" height="32" rx="8" fill="{PANEL}"/>'
           f'<circle cx="16" cy="14" r="7" fill="{MOON}"/><path d="M0 22c6-4 10-3 15 0s11 3 17-1v3a8 8 0 0 1-8 8H8a8 8 0 0 1-8-8z" '
           f'fill="#4a578c"/></svg>')
    out = QIcon()
    for k in (1, 2):
        pix = QPixmap(size * k, size * k)
        pix.fill(Qt.GlobalColor.transparent)
        p = QPainter(pix)
        QSvgRenderer(QByteArray(svg.encode())).render(p, QRectF(0, 0, size * k, size * k))
        p.end()
        pix.setDevicePixelRatio(k)
        out.addPixmap(pix)
    return out


def mix(a: str, b: str, t: float) -> str:
    """Colour `t` of the way from a to b."""
    x, y = QColor(a), QColor(b)
    return QColor(*(round(p + (q - p) * t) for p, q in ((x.red(), y.red()), (x.green(), y.green()), (x.blue(), y.blue())))).name()


ICONS = {       # thin lines on a 24 x 24 grid
    "overview": '<path d="M3 12a9 9 0 1 1 18 0"/><path d="M12 12l4-5"/><path d="M5 17h14"/><circle cx="12" cy="12" r="1.4"/>',
    "farm": '<path d="M14 3v9a5 5 0 0 1-10 0v-1"/><path d="M4 11l3 3"/><path d="M14 3h4"/><path d="M17 20c1-2 3-2 4 0"/>',
    "reports": '<path d="M4 20V11M10 20V5M16 20v-7M21 20H3"/>',
    "profiles": '<rect x="7" y="7" width="14" height="13" rx="2"/><path d="M3 16V5a2 2 0 0 1 2-2h11"/>',
    "diagnostics": '<path d="M2 12h5l3-7 4 14 3-7h5"/>',
    "search": '<circle cx="11" cy="11" r="6.5"/><path d="M16 16l5 5"/>',
}


@functools.cache
def icon(name: str, colour: str = DIM, active: str = MOON_LIGHT, size: int = 20) -> QIcon:
    out = QIcon()
    for state, c in ((QIcon.State.Off, colour), (QIcon.State.On, active)):
        svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="{c}" stroke-width="1.8" '
               f'stroke-linecap="round" stroke-linejoin="round">{ICONS[name]}</svg>')
        for k in (1, 2):
            pix = QPixmap(size * k, size * k)
            pix.fill(Qt.GlobalColor.transparent)
            p = QPainter(pix)
            QSvgRenderer(QByteArray(svg.encode())).render(p, QRectF(0, 0, size * k, size * k))
            p.end()
            pix.setDevicePixelRatio(k)
            out.addPixmap(pix, QIcon.Mode.Normal, state)
    return out
