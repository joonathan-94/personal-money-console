"""Three little shadows drawn by hand: a wisp, a spirit with loose hands and a big grin."""

from __future__ import annotations

from dataclasses import dataclass
from math import cos, pi, sin

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPainterPath, QPen, QRadialGradient

from money_console.presentation.palettes import Look

BOX = 48  # Side of the square where each creature is drawn, before scaling it.


@dataclass(frozen=True, slots=True)
class Pose:
    """How a creature is at one moment. The default one is a good still picture."""

    time: float = 0.0  # Seconds, for what moves all the time.
    open: float = 1.0  # Eyes: 0 closed, 1 open.
    gaze: float = 0.0  # Where it looks: -1 left, 1 right.
    tongue: float = 0.0  # 0 inside, 1 all out.
    wink: bool = False  # Only the eye on the right closes.


def draw_creature(painter: QPainter, stage: int, pose: Pose, look: Look) -> None:
    """Draw the creature of a stage, 0 to 2, in a square of side `BOX`."""
    (_wisp, _spirit, _shade)[stage](painter, pose, look)


def _mix(one: str, other: str, part: float, alpha: float = 1.0) -> QColor:
    a, b = QColor(one), QColor(other)
    color = QColor(
        round(a.red() + (b.red() - a.red()) * part),
        round(a.green() + (b.green() - a.green()) * part),
        round(a.blue() + (b.blue() - a.blue()) * part),
    )
    color.setAlphaF(alpha)
    return color


def _halo(painter: QPainter, center: QPointF, radius: float, look: Look) -> None:
    glow = QRadialGradient(center, radius)
    for position, alpha in ((0, 0.55), (0.65, 0.22), (1, 0.0)):
        color = QColor(look.accent_alt)
        color.setAlphaF(alpha)
        glow.setColorAt(position, color)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(glow)
    painter.drawEllipse(center, radius, radius)


def _skin(painter: QPainter, path: QPainterPath, look: Look) -> None:
    """Fill a body with light from above and a bright rim."""
    area = path.boundingRect()
    fill = QLinearGradient(area.topLeft(), area.bottomRight())
    fill.setColorAt(0, _mix(look.accent_alt, look.selected_text, 0.3))
    fill.setColorAt(0.5, QColor(look.accent_alt))
    fill.setColorAt(1, _mix(look.accent_alt, look.window, 0.55))
    painter.fillPath(path, fill)
    painter.strokePath(path, QPen(_mix(look.accent_alt, look.selected_text, 0.55, 0.8), 1.0))


def _eyes(
    painter: QPainter, center: QPointF, apart: float, size: float, pose: Pose, look: Look
) -> None:
    for side in (-1, 1):
        middle = center + QPointF(side * apart, 0)
        inner = middle + QPointF(-side * size, size * 0.45)
        outer = middle + QPointF(side * size, -size * 0.75)
        if pose.open < 0.15 or (pose.wink and side > 0):
            painter.setPen(QPen(QColor(look.window), 1.6))
            lid = QPainterPath(middle + QPointF(-size, 0))
            lid.quadTo(middle + QPointF(0, size), middle + QPointF(size, 0))
            painter.strokePath(lid, painter.pen())
            continue
        eye = QPainterPath(inner)
        eye.lineTo(outer)
        low = middle + QPointF(0, size * 1.5 * pose.open)
        eye.quadTo(low + QPointF(side * size * 0.6, 0), inner)
        painter.fillPath(eye, QColor(look.selected_text))
        painter.save()
        painter.setClipPath(eye)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(look.danger))
        pupil = middle + QPointF(pose.gaze * size * 0.4, size * 0.2)
        painter.drawEllipse(pupil, size * 0.4, size * 0.5)
        painter.setBrush(QColor(look.window))
        painter.drawEllipse(pupil, size * 0.14, size * 0.3)
        painter.restore()


def _grin(
    painter: QPainter, center: QPointF, half: float, depth: float, pose: Pose, look: Look
) -> None:
    left, right = center + QPointF(-half, -depth * 0.3), center + QPointF(half, -depth * 0.3)
    mouth = QPainterPath(left)
    mouth.quadTo(center + QPointF(0, depth * 0.5), right)
    mouth.quadTo(center + QPointF(0, depth * 2.1), left)
    painter.fillPath(mouth, QColor(look.window))
    painter.save()
    painter.setClipPath(mouth)
    teeth = QPainterPath(left)
    count = 6
    for tooth in range(count):
        x = left.x() + 2 * half * (tooth + 0.5) / count
        teeth.lineTo(x, center.y() + depth * 0.65)
        teeth.lineTo(x + half / count, center.y() + depth * 0.05)
    teeth.lineTo(right.x(), left.y() - depth)
    teeth.lineTo(left.x(), left.y() - depth)
    painter.fillPath(teeth, QColor(look.selected_text))
    painter.restore()
    if pose.tongue > 0:
        tip = center + QPointF(sin(pose.time * 6) * 1.2, depth * (0.9 + 1.2 * pose.tongue))
        tongue = QPainterPath(center + QPointF(-half * 0.3, depth * 0.8))
        tongue.quadTo(tip + QPointF(-half * 0.32, 2), tip + QPointF(0, 2.5))
        tongue.quadTo(tip + QPointF(half * 0.32, 2), center + QPointF(half * 0.3, depth * 0.8))
        painter.fillPath(tongue, QColor(look.danger))


def _wisp(painter: QPainter, pose: Pose, look: Look) -> None:
    """A drop of smoke whose tail never stays still."""
    center = QPointF(24, 27)
    _halo(painter, center, 23, look)
    _gas(painter, center, pose.time, look)
    for number in range(3):  # Puffs that leave the tip of the tail.
        rise = (pose.time * 0.45 + number / 3) % 1
        color = _mix(look.accent_alt, look.window, 0.1, 0.6 * (1 - rise))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(color)
        puff = QPointF(31 + 7 * rise + 2 * sin(pose.time * 2 + number * 2), 12 - 9 * rise)
        painter.drawEllipse(puff, 3 - 1.8 * rise, 3 - 1.8 * rise)
    wag = sin(pose.time * 2.4) * 3
    body = QPainterPath(QPointF(33 + wag, 8))
    body.cubicTo(QPointF(30, 14), QPointF(38, 18), QPointF(38, 28))
    body.cubicTo(QPointF(38, 36), QPointF(32, 41), QPointF(24, 41))
    body.cubicTo(QPointF(16, 41), QPointF(10, 36), QPointF(10, 28))
    body.cubicTo(QPointF(10, 19), QPointF(18, 14), QPointF(24, 15))
    body.cubicTo(QPointF(29, 15), QPointF(29, 11), QPointF(33 + wag, 8))
    _skin(painter, body, look)
    _eyes(painter, QPointF(24, 25), 6.5, 4.6, pose, look)
    _grin(painter, QPointF(24, 33), 6, 3, pose, look)


def _gas(painter: QPainter, center: QPointF, time: float, look: Look) -> None:
    """Clouds that go around and swell, and two faint echoes of a ghost behind."""
    painter.setPen(Qt.PenStyle.NoPen)
    for number in range(9):
        angle = 2 * pi * number / 9 + time * (0.5 if number % 2 else -0.35)
        reach = 17 + 2.5 * sin(time * 1.7 + number * 2)
        place = center + QPointF(reach * cos(angle), reach * 0.85 * sin(angle))
        size = 4.5 + 2 * sin(time * 2.3 + number)
        cloud = QRadialGradient(place, size)
        cloud.setColorAt(0, _mix(look.accent_alt, look.window, 0.15, 0.75))
        cloud.setColorAt(1, _mix(look.accent_alt, look.window, 0.4, 0.0))
        painter.setBrush(cloud)
        painter.drawEllipse(place, size, size)
    for side in (-1, 1):
        drift = sin(time * 1.3 + side) * 2
        echo = center + QPointF(side * (19 + drift), -9 * side + drift)
        painter.setBrush(_mix(look.accent_alt, look.selected_text, 0.3, 0.3))
        painter.drawEllipse(echo, 3.4, 4)
        painter.setBrush(_mix(look.window, look.window, 0, 0.7))
        for eye in (-1.3, 1.3):
            painter.drawEllipse(echo + QPointF(eye, -0.6), 0.8, 1.1)


def _spirit(painter: QPainter, pose: Pose, look: Look) -> None:
    """A head with a crest of flames and two hands of its own."""
    _halo(painter, QPointF(24, 22), 24, look)
    sway = sin(pose.time * 3) * 1.6
    head = QPainterPath(QPointF(24 + sway, 2))
    head.quadTo(QPointF(27, 10), QPointF(33, 9))
    head.quadTo(QPointF(40 + sway, 7), QPointF(42 + sway, 3))
    head.cubicTo(QPointF(42, 12), QPointF(39, 14), QPointF(39, 19))
    head.cubicTo(QPointF(39, 30), QPointF(30, 33), QPointF(29 - sway, 43))
    head.quadTo(QPointF(25, 36), QPointF(19, 34))
    head.cubicTo(QPointF(12, 31), QPointF(9, 26), QPointF(9, 19))
    head.cubicTo(QPointF(9, 14), QPointF(6, 12), QPointF(6 - sway, 3))
    head.quadTo(QPointF(10, 9), QPointF(16, 9))
    head.quadTo(QPointF(21, 10), QPointF(24 + sway, 2))
    _skin(painter, head, look)
    _eyes(painter, QPointF(24, 18), 6.8, 4.8, pose, look)
    _grin(painter, QPointF(24, 26), 7.5, 3.4, pose, look)
    for side, phase in ((-1, 0.0), (1, pi)):
        place = QPointF(24 + side * 19, 35 + 2.5 * sin(pose.time * 2.2 + phase))
        hand = QPainterPath()
        hand.setFillRule(Qt.FillRule.WindingFill)
        hand.addEllipse(place, 4, 3.6)
        for finger in (-1, 0, 1):
            hand.addEllipse(place + QPointF(finger * 3 + side, 4 - abs(finger)), 1.5, 2.8)
        _skin(painter, hand.simplified(), look)


def _shade(painter: QPainter, pose: Pose, look: Look) -> None:
    """A broad shadow with curled horns, sitting on its own dark."""
    _halo(painter, QPointF(24, 27), 24, look)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(_mix(look.window, look.accent_alt, 0.25, 0.8))
    painter.drawEllipse(QPointF(24, 44), 18 - sin(pose.time * 1.6), 3)
    breath = sin(pose.time * 1.6) * 0.8
    body = QPainterPath(QPointF(24, 11 - breath))
    body.cubicTo(QPointF(29, 11 - breath), QPointF(33, 13), QPointF(35, 14))
    body.cubicTo(QPointF(37, 8), QPointF(41, 4), QPointF(46, 6))  # Right horn.
    body.cubicTo(QPointF(41, 8), QPointF(41, 14), QPointF(42, 21))
    body.cubicTo(QPointF(47 + breath, 30), QPointF(45, 43), QPointF(35, 43))
    body.quadTo(QPointF(30, 40), QPointF(24, 43))
    body.quadTo(QPointF(18, 40), QPointF(13, 43))
    body.cubicTo(QPointF(3, 43), QPointF(1 - breath, 30), QPointF(6, 21))
    body.cubicTo(QPointF(7, 14), QPointF(7, 8), QPointF(2, 6))  # Left horn.
    body.cubicTo(QPointF(7, 4), QPointF(11, 8), QPointF(13, 14))
    body.cubicTo(QPointF(15, 13), QPointF(19, 11 - breath), QPointF(24, 11 - breath))
    _skin(painter, body, look)
    _eyes(painter, QPointF(24, 22), 8.5, 5.6, pose, look)
    _grin(painter, QPointF(24, 31), 14, 4.6, pose, look)


def draw_smile(painter: QPainter, center: QPointF, strength: float, look: Look) -> None:
    """Only the eyes and the grin of someone hiding in the dark."""
    painter.save()
    painter.setOpacity(strength)
    _halo(painter, center, 20, look)
    pose = Pose()
    _eyes(painter, center + QPointF(0, -6), 7, 4.5, pose, look)
    color = QColor(look.selected_text)
    painter.setPen(QPen(color, 1.3))
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.drawArc(QRectF(center.x() - 11, center.y() - 8, 22, 16), 205 * 16, 130 * 16)
    painter.restore()
