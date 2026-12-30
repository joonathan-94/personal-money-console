"""A small ball drawn by hand, for the panel of the console theme."""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPen

from money_console.presentation.palettes import Look


def draw_ball(painter: QPainter, center: QPointF, radius: float, angle: float, look: Look) -> None:
    """Violet above, light below, a dark band and a button; `angle` turns it, in degrees."""
    painter.save()
    painter.translate(center)
    painter.rotate(angle)
    area = QRectF(-radius, -radius, 2 * radius, 2 * radius)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor(look.accent_alt))
    painter.drawPie(area, 0, 180 * 16)
    painter.setBrush(QColor(look.selected_text))
    painter.drawPie(area, 180 * 16, 180 * 16)
    dark = QColor(look.window)
    band = QPen(dark, max(radius * 0.2, 1.0))
    band.setCapStyle(Qt.PenCapStyle.FlatCap)
    painter.setPen(band)
    painter.drawLine(QPointF(-radius, 0), QPointF(radius, 0))
    painter.setBrush(dark)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.drawEllipse(QPointF(0, 0), radius * 0.34, radius * 0.34)
    painter.setBrush(QColor(look.accent))
    painter.drawEllipse(QPointF(0, 0), radius * 0.18, radius * 0.18)
    painter.restore()
