"""The beckoning cat of good fortune, with a look of its own in each theme.

In the light theme it is white porcelain with patches, in the dark one a black cat with
gold, and in the console theme a drawing of light that visits the rain panel.
"""

from __future__ import annotations

from math import pi, sin

from PySide6.QtCore import QEvent, QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QMouseEvent, QPainter, QPainterPath, QPaintEvent, QPen
from PySide6.QtWidgets import QWidget

from money_console.presentation.matrix_effects import Animation
from money_console.presentation.motion import motion
from money_console.presentation.theme import is_light, is_matrix

WIDTH, HEIGHT = 48, 56  # Size of the drawing, before scaling it.
FRAME_MS = 50
WAVE_EVERY, WAVE = 6.0, 2.4  # Seconds: how often it beckons, and for how long.
COIN = 1.2  # Seconds that a coin flies when the cat is clicked.

# Fur, line, patch, inner ear, collar and gold of each look.
COLORS = {
    "light": ("#fffdf8", "#8a7f74", "#e8a04c", "#f2b8ad", "#c4493d", "#d9a62e"),
    "dark": ("#23212b", "#9c8fc4", "#35313f", "#6d5a8c", "#7b5fc0", "#d8b455"),
    "matrix": ("#0a1410", "#7dffc8", "#12261d", "#b493ff", "#b493ff", "#ffe27a"),
}


def beckon(time: float) -> float:
    """Return how far down the raised paw is, from 0 to 1."""
    into = time % WAVE_EVERY
    if into >= WAVE:
        return 0.0
    return abs(sin(pi * 3 * into / WAVE))


def cat_style() -> str:
    """Return the look that goes with the theme on screen."""
    if is_matrix():
        return "matrix"
    return "light" if is_light() else "dark"


def draw_maneki(painter: QPainter, style: str, time: float, *, napping: bool = False) -> None:
    """Draw the cat in a box of `WIDTH` by `HEIGHT`."""
    fur, line, patch, ear, collar, gold = (QColor(color) for color in COLORS[style])
    outline = QPen(line, 1.1)
    painter.setPen(outline)
    painter.setBrush(fur)
    painter.drawEllipse(QPointF(24, 52), 17, 3)  # Its cushion.
    painter.drawEllipse(QRectF(10, 27, 28, 26))  # Body.
    for side in (-1, 1):
        tip = QPainterPath(QPointF(24 + side * 5, 11))
        tip.lineTo(24 + side * 14, 3)
        tip.lineTo(24 + side * 15, 18)
        painter.drawPath(tip)
        inner = QPainterPath(QPointF(24 + side * 9, 11))
        inner.lineTo(24 + side * 13, 7)
        inner.lineTo(24 + side * 13, 14)
        painter.fillPath(inner, ear)
    painter.drawEllipse(QPointF(24, 21), 15, 13)  # Head.
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(patch)
    painter.drawChord(QRectF(10, 9, 17, 14), 60 * 16, 160 * 16)
    painter.drawEllipse(QPointF(33, 45), 4, 5)
    painter.setPen(QPen(line, 1.2))
    painter.setBrush(Qt.BrushStyle.NoBrush)
    for side in (-1, 1):  # Smiling eyes, which close for a moment now and then.
        x = 24 + side * 6
        if napping or time % 4.3 > 4.1:
            painter.drawLine(QPointF(x - 2.5, 20), QPointF(x + 2.5, 20))
        else:
            painter.drawArc(QRectF(x - 2.8, 18.5, 5.6, 5), 20 * 16, 140 * 16)
        for lift in (-1.5, 1.5):
            painter.drawLine(QPointF(24 + side * 10, 25), QPointF(24 + side * 18, 25 + lift))
    painter.drawArc(QRectF(21, 23.5, 3, 3.5), 180 * 16, 180 * 16)
    painter.drawArc(QRectF(24, 23.5, 3, 3.5), 180 * 16, 180 * 16)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(ear)
    painter.drawEllipse(QPointF(24, 23.5), 1.5, 1.1)
    painter.setBrush(collar)
    painter.drawRoundedRect(QRectF(13, 31.5, 22, 3.6), 1.8, 1.8)
    painter.setBrush(gold)
    swing = sin(time * 3) * 0.8 * (1 if beckon(time) else 0.3)
    painter.drawEllipse(QPointF(24 + swing, 37), 3, 3)
    painter.setPen(outline)
    painter.drawEllipse(QPointF(21, 44), 6, 7.5)  # The coin it holds.
    painter.setPen(QPen(line, 1))
    for y in (41, 44, 47):
        painter.drawLine(QPointF(19, y), QPointF(23, y))
    painter.setBrush(fur)
    painter.setPen(outline)
    painter.drawEllipse(QPointF(16, 47), 4, 3.2)
    painter.save()  # The raised paw, which turns at its elbow.
    painter.translate(37, 34)
    painter.rotate(34 * beckon(time))
    painter.drawRoundedRect(QRectF(-3.5, -19, 9, 21), 4.5, 4.5)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(ear)
    painter.drawEllipse(QPointF(1, -14), 2.2, 2.6)
    painter.restore()


class ManekiNeko(QWidget):
    """Sits in the free space of the menu in the light and dark themes."""

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self._time = 0.0
        self._coin: float | None = None  # Since when a coin is flying.
        self.animation = Animation(self, self._advance, FRAME_MS, console=False)
        self.setToolTip("Maneki-neko: que no falte la fortuna")

    def changeEvent(self, event: QEvent) -> None:  # noqa: N802
        super().changeEvent(event)
        if event.type() == QEvent.Type.StyleChange:
            self.update()

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton and motion().enabled:
            self._time -= self._time % WAVE_EVERY  # It beckons right away.
            self._coin = self._time

    def paintEvent(self, _event: QPaintEvent) -> None:  # noqa: N802
        if is_matrix() or self.height() < HEIGHT + 8:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.translate((self.width() - WIDTH) / 2, self.height() - HEIGHT - 4)
        style = cat_style()
        painter.setOpacity(0.92)
        draw_maneki(painter, style, self._time if motion().enabled else WAVE)
        if self._coin is None:
            return
        part = (self._time - self._coin) / COIN
        if part < 1:
            painter.setOpacity(1 - part)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(COLORS[style][5]))
            painter.drawEllipse(QPointF(8 - 6 * part, 36 - 34 * part), 4, 4)

    def _advance(self) -> None:
        self._time += FRAME_MS / 1000
        if self._coin is not None and self._time - self._coin >= COIN:
            self._coin = None
        self.update()
