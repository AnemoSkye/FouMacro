"""The sky over the window. It takes the colour and weather of the biome that is on, so one glance says what is happening
in the game. Painted once per biome and size, not animated: the PC has a game to run."""
from __future__ import annotations

import random

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap, QRadialGradient
from PySide6.QtWidgets import QWidget

from ..alerts.biomes import CONCERTS, hexcolour, known
from . import theme

NIGHT = "#121629"


def _alpha(colour: str, a: int) -> QColor:
    c = QColor(colour)
    c.setAlpha(a)
    return c


def _hills(w: float, h: float, base: float, wave: float, seed: int) -> QPainterPath:
    r, path = random.Random(seed), QPainterPath()
    path.moveTo(0, h)
    path.lineTo(0, h * base)
    x, step = 0.0, w / 6
    while x < w:
        y = h * (base + r.uniform(-wave, wave))
        path.quadTo(QPointF(x + step / 2, y), QPointF(x + step, h * (base + r.uniform(-wave, wave) / 3)))
        x += step
    path.lineTo(w, h)
    path.closeSubpath()
    return path


def paint_sky(p: QPainter, w: int, h: int, biome: str, moon: float = 0.60, disc: bool = True) -> None:
    name = known(biome)
    tint = hexcolour(biome) if biome and name != "NORMAL" else "#4f63b0"
    r = random.Random(name or "none")
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    g = QLinearGradient(0, 0, 0, h)
    g.setColorAt(0, QColor(theme.mix(NIGHT, tint, 0.28)))
    g.setColorAt(1, QColor(theme.mix(NIGHT, tint, 0.72)))
    p.fillRect(0, 0, w, h, g)

    # ---- moon and its glow
    mx, my, mr = w * moon, h * 0.40, min(h * 0.24, 34)
    glow = QRadialGradient(QPointF(mx, my), mr * 4)
    glow.setColorAt(0, _alpha(theme.mix(tint, "#ffffff", 0.6), 110))
    glow.setColorAt(1, _alpha(tint, 0))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(glow)
    p.drawEllipse(QPointF(mx, my), mr * 4, mr * 4)
    if disc:                                # no room for it behind the buttons in the low header
        p.setBrush(QColor(theme.mix(tint, "#fff6d8", 0.78)))
        p.drawEllipse(QPointF(mx, my), mr, mr)

    _weather(p, name, w, h, tint, r, mx)
    p.setPen(Qt.PenStyle.NoPen)
    for base, wave, part, seed in ((0.78, 0.10, 0.34, 4), (0.90, 0.07, 0.16, 9)):
        p.setBrush(QColor(theme.mix(NIGHT, tint, part)))
        p.drawPath(_hills(w, h, base, wave, seed))

    # ---- darker on the left, where the words are, and a little on the right, under the buttons
    shade = QLinearGradient(0, 0, w, 0)
    for at, a in ((0, 205), (moon - 0.22, 150), (moon - 0.04, 0), (moon + 0.10, 0), (1, 90)):
        shade.setColorAt(at, _alpha(NIGHT, a))
    p.fillRect(0, 0, w, h, shade)


def _weather(p: QPainter, name: str, w: int, h: int, tint: str, r: random.Random, mx: float) -> None:
    pale, area = theme.mix(tint, "#ffffff", 0.7), w * h / 200_000
    dots = lambda n: [(r.uniform(0, w), r.uniform(0, h * 0.85)) for _ in range(int(n * area) + 4)]
    pen = lambda width, a, c=pale: p.setPen(QPen(_alpha(c, a), width, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))

    def round_dots(n, low, high, a, c=pale):
        p.setPen(Qt.PenStyle.NoPen)
        for x, y in dots(n):
            p.setBrush(_alpha(c, r.randint(a // 2, a)))
            s = r.uniform(low, high)
            p.drawEllipse(QPointF(x, y), s, s)

    if name == "RAINY" or name == "BLOOD RAIN":
        pen(1.3, 120)
        for x, y in dots(130):
            p.drawLine(QPointF(x, y), QPointF(x - 5, y + 17))
    elif name == "SNOWY":
        round_dots(120, 0.9, 2.8, 230)
    elif name == "WINDY":
        for x, y in dots(16):
            pen(r.uniform(1, 2), 130)
            p.setBrush(Qt.BrushStyle.NoBrush)
            curl, n = QPainterPath(QPointF(x, y)), r.uniform(50, 130)
            curl.cubicTo(x + n * 0.4, y - 12, x + n * 0.6, y + 12, x + n, y - 3)
            p.drawPath(curl)
    elif name == "SAND STORM":
        for x, y in dots(110):
            pen(r.uniform(0.8, 2.2), 95)
            p.drawLine(QPointF(x, y), QPointF(x + r.uniform(12, 60), y + 3))
    elif name == "HELL":
        round_dots(80, 0.8, 2.6, 240, "#ffb066")
    elif name == "HEAVEN":
        p.setPen(Qt.PenStyle.NoPen)
        for i in range(7):
            x = mx + w * (i * 0.055 - 0.18)
            ray = QPainterPath(QPointF(mx, -10))
            ray.lineTo(x, h)
            ray.lineTo(x + w * 0.022, h)
            ray.closeSubpath()
            p.setBrush(_alpha("#fff6d0", 34))
            p.drawPath(ray)
        round_dots(20, 0.7, 1.6, 200)
    elif name == "CORRUPTION":
        p.setPen(Qt.PenStyle.NoPen)
        for x, y in dots(20):
            s, shard = r.uniform(4, 13), QPainterPath()
            shard.moveTo(x, y - s * 1.7)
            shard.lineTo(x + s * 0.6, y)
            shard.lineTo(x, y + s)
            shard.lineTo(x - s * 0.6, y)
            shard.closeSubpath()
            p.setBrush(_alpha(pale, r.randint(50, 130)))
            p.drawPath(shard)
    elif name == "GLITCHED":
        p.setPen(Qt.PenStyle.NoPen)
        for x, y in dots(46):
            p.setBrush(_alpha(r.choice((pale, tint, "#ffffff", "#ff6bd6")), r.randint(60, 160)))
            p.drawRect(QRectF(round(x / 8) * 8, round(y / 6) * 6, r.choice((8, 16, 40, 72)), r.choice((3, 6))))
    elif name == "CYBERSPACE":
        pen(1, 90)
        low = h * 0.62
        for i in range(-14, 30):
            p.drawLine(QPointF(mx + (i - 8) * 22, low), QPointF(mx + (i - 8) * 120, h))
        for k in (0.0, 0.10, 0.26, 0.52, 0.86):
            p.drawLine(QPointF(0, low + (h - low) * k), QPointF(w, low + (h - low) * k))
        round_dots(24, 0.6, 1.4, 200)
    elif name in CONCERTS:
        p.setPen(Qt.PenStyle.NoPen)
        for i in range(6):
            x, lean = w * (0.40 + i * 0.09), (i - 2.5) * 34
            beam = QPainterPath(QPointF(x, h))
            beam.lineTo(x + lean - 22, 0)
            beam.lineTo(x + lean + 22, 0)
            beam.closeSubpath()
            p.setBrush(_alpha(pale, 40))
            p.drawPath(beam)
    else:                                       # a clear night, with more stars the stranger the place
        round_dots(90 if name in ("STARFALL", "DREAMSPACE", "SINGULARITY") else 34, 0.6, 1.9, 230)
        if name == "STARFALL":
            for x, y in dots(9):
                n = r.uniform(26, 70)
                trail = QLinearGradient(x, y, x + n, y - n * 0.6)
                trail.setColorAt(0, _alpha("#ffffff", 230))
                trail.setColorAt(1, _alpha("#ffffff", 0))
                p.setPen(QPen(trail, 2))
                p.drawLine(QPointF(x, y), QPointF(x + n, y - n * 0.6))


class Sky(QWidget):
    """Put a layout on it like on any other widget."""

    def __init__(self):
        super().__init__()
        self.biome, self.moon, self.disc = "", 0.60, True        # where the moon stands, as a part of the width
        self._pix: tuple | None = None

    def show_biome(self, biome: str) -> None:
        if biome != self.biome:
            self.biome = biome
            self.update()

    def paintEvent(self, _) -> None:
        k = self.devicePixelRatioF()
        key = (self.biome, self.width(), self.height(), k, self.moon, self.disc)
        if self._pix is None or self._pix[0] != key:
            pix = QPixmap(round(self.width() * k), round(self.height() * k))
            pix.setDevicePixelRatio(k)
            q = QPainter(pix)
            paint_sky(q, self.width(), self.height(), self.biome, self.moon, self.disc)
            q.end()
            self._pix = (key, pix)
        QPainter(self).drawPixmap(0, 0, self._pix[1])
