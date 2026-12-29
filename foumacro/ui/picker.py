"""The picture you draw regions on."""
from __future__ import annotations

import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QImage, QPainter, QPen
from PySide6.QtWidgets import QSizePolicy, QWidget

from ..vision.roi import Roi
from . import theme


def to_image(rgb: np.ndarray) -> QImage:
    rgb = np.ascontiguousarray(rgb)
    h, w = rgb.shape[:2]
    return QImage(rgb.data, w, h, 3 * w, QImage.Format.Format_RGB888).copy()


class RegionPicker(QWidget):
    """Shows a frame of the game with one region marked. Drag to draw a new one, arrow keys move it a pixel, and
    Shift with an arrow key resizes it."""

    changed = Signal(object)

    def __init__(self):
        super().__init__()
        self.image: QImage | None = None
        self.size_px = (1920, 1080)
        self.roi: Roi | None = None
        self.others: list[Roi] = []
        self._from: QPointF | None = None
        self.setMinimumHeight(260)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAccessibleName("Region picker")

    def show_frame(self, rgb: np.ndarray | None) -> None:
        self.image = None if rgb is None else to_image(rgb)
        if rgb is not None:
            self.size_px = (rgb.shape[1], rgb.shape[0])
        self.update()

    def show_roi(self, roi: Roi | None, others=()) -> None:
        self.roi, self.others = roi, list(others)
        self.update()

    def _area(self) -> QRectF:
        """Where the picture sits, keeping its shape."""
        w, h = self.size_px
        k = min(self.width() / w, self.height() / h)
        return QRectF((self.width() - w * k) / 2, 0, w * k, h * k)

    def _at(self, p: QPointF) -> tuple[float, float]:
        a = self._area()
        return min(1.0, max(0.0, (p.x() - a.x()) / a.width())), min(1.0, max(0.0, (p.y() - a.y()) / a.height()))

    def _rect(self, r: Roi) -> QRectF:
        a = self._area()
        return QRectF(a.x() + r.x * a.width(), a.y() + r.y * a.height(), r.w * a.width(), r.h * a.height())

    def paintEvent(self, _) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        a = self._area()
        p.fillRect(a, QColor(theme.FIELD))
        if self.image is not None:
            p.drawImage(a, self.image)
        else:
            p.setPen(QColor(theme.FAINT))
            p.drawText(a, int(Qt.AlignmentFlag.AlignCenter), "Take a picture of the game to see where the regions sit")
        p.setPen(QPen(QColor(255, 255, 255, 60), 1))
        for r in self.others:
            p.drawRect(self._rect(r))
        if self.roi is not None:
            box = self._rect(self.roi)
            if self.image is not None:              # everything but the region goes darker
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QColor(0, 0, 0, 90))
                for r in (QRectF(a.x(), a.y(), a.width(), box.y() - a.y()),
                          QRectF(a.x(), box.bottom(), a.width(), a.bottom() - box.bottom()),
                          QRectF(a.x(), box.y(), box.x() - a.x(), box.height()),
                          QRectF(box.right(), box.y(), a.right() - box.right(), box.height())):
                    p.drawRect(r)
                p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(QColor(theme.WARN), 2))
            p.drawRect(box)
        if self.hasFocus():
            p.setPen(QPen(QColor(theme.DIM), 1))
            p.drawRect(a.adjusted(0, 0, -1, -1))

    def mousePressEvent(self, e) -> None:
        self._from = e.position()

    def mouseMoveEvent(self, e) -> None:
        if self._from is not None:
            self._draw(e.position())

    def mouseReleaseEvent(self, e) -> None:
        if self._from is not None and self._draw(e.position()):
            self.changed.emit(self.roi)
        self._from = None

    def _draw(self, to: QPointF) -> bool:
        x0, y0 = self._at(self._from)
        x1, y1 = self._at(to)
        w, h = self.size_px
        if abs(x1 - x0) * w < 4 or abs(y1 - y0) * h < 4:
            return False                            # a click, not a drag
        self.roi = Roi(round(min(x0, x1), 5), round(min(y0, y1), 5), round(abs(x1 - x0), 5), round(abs(y1 - y0), 5))
        self.update()
        return True

    def keyPressEvent(self, e) -> None:
        step = {Qt.Key.Key_Left: (-1, 0), Qt.Key.Key_Right: (1, 0), Qt.Key.Key_Up: (0, -1), Qt.Key.Key_Down: (0, 1)}.get(e.key())
        if step is None or self.roi is None:
            return super().keyPressEvent(e)
        dx, dy = step[0] / self.size_px[0], step[1] / self.size_px[1]
        r = self.roi
        try:
            self.roi = Roi(r.x, r.y, r.w + dx, r.h + dy) if e.modifiers() & Qt.KeyboardModifier.ShiftModifier else \
                Roi(r.x + dx, r.y + dy, r.w, r.h)
        except ValueError:
            return None
        self.update()
        self.changed.emit(self.roi)
        return None
