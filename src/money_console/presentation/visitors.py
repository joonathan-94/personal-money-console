"""Little visitors of the rain panel: a spark imp, two cats and a beckoning one."""

from __future__ import annotations

from math import cos, pi, sin

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (
    QColor,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPolygonF,
    QRadialGradient,
)

from money_console.presentation.maneki_neko import HEIGHT, WIDTH, draw_maneki
from money_console.presentation.palettes import Look, Tone

VISITORS = ("imp", "coin_cat", "slender_cat", "lucky_cat")
STAY = 6.0  # Seconds that a visit lasts.


def draw_visitor(painter: QPainter, kind: str, age: float, area: QRectF, look: Look) -> None:
    """Draw a visitor on the floor of `area`, `age` seconds after it arrived."""
    light = max(0.0, min(age / 0.6, (STAY - age) / 0.6, 1.0))
    scale = min(max(area.height() / 108, 1.0), 1.7)  # They grow with the panel.
    area = area.adjusted(0, 0, 0, -9)  # Above the shaded end of the screen.
    painter.save()
    painter.setClipRect(area)
    painter.setOpacity(light)
    _stage(painter, area, look)
    painter.setOpacity(0.95 * light)
    painter.translate(area.bottomLeft())
    painter.scale(scale, scale)
    floor = QRectF(0, -area.height() / scale, area.width() / scale, area.height() / scale)
    drawings = (_imp, _coin_cat, _slender_cat, _lucky_cat)
    drawings[VISITORS.index(kind)](painter, age, floor, look)
    painter.restore()


def _stage(painter: QPainter, area: QRectF, look: Look) -> None:
    """Dim the rain near the floor and draw a line of light on it."""
    dark, clear = QColor(look.window), QColor(look.window)
    dark.setAlphaF(0.9)
    clear.setAlpha(0)
    height = area.height() * 0.55
    shade = QLinearGradient(0, area.bottom() - height, 0, area.bottom())
    shade.setColorAt(0, clear)
    shade.setColorAt(0.6, dark)
    painter.fillRect(QRectF(area.left(), area.bottom() - height, area.width(), height), shade)
    line = QLinearGradient(area.left(), 0, area.right(), 0)
    glow, faded = QColor(look.accent), QColor(look.accent)
    faded.setAlpha(0)
    glow.setAlphaF(0.6)
    for position, color in ((0, faded), (0.5, glow), (1, faded)):
        line.setColorAt(position, color)
    painter.fillRect(QRectF(area.left(), area.bottom() - 2.5, area.width(), 1.2), line)


def _shade_under(painter: QPainter, x: float, y: float, width: float, look: Look) -> None:
    color = QColor(look.accent_alt)
    color.setAlphaF(0.28)
    _fill(painter, color)
    painter.drawEllipse(QPointF(x, y), width, 2.2)


def _volume(painter: QPainter, center: QPointF, radius: float, color: QColor) -> None:
    """Fill the next shapes with light that comes from above."""
    light = QRadialGradient(center - QPointF(radius * 0.4, radius * 0.6), radius * 1.9)
    light.setColorAt(0, color.lighter(135))
    light.setColorAt(0.55, color)
    light.setColorAt(1, color.darker(150))
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(light)


def _lucky_cat(painter: QPainter, age: float, area: QRectF, look: Look) -> None:
    """The beckoning cat, drawn in light."""
    painter.translate(area.center().x() - WIDTH / 2, area.bottom() - HEIGHT + 1)
    draw_maneki(painter, "matrix", age)


def _points(*points: tuple[float, float]) -> QPolygonF:
    return QPolygonF([QPointF(x, y) for x, y in points])


def _fill(painter: QPainter, color: QColor) -> None:
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(color)


def _line(painter: QPainter, color: QColor, width: float) -> None:
    pen = QPen(color, width)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    painter.setPen(pen)
    painter.setBrush(Qt.BrushStyle.NoBrush)


def _coin(painter: QPainter, center: QPointF, radius: float, turn: float, look: Look) -> None:
    """A coin that spins: its width follows the turn."""
    gold = QColor(look.tones[Tone.WARNING])
    width = max(radius * abs(cos(turn)), 0.8)
    _fill(painter, gold)
    painter.drawEllipse(center, width, radius)
    _line(painter, QColor(look.window), 1.0)
    painter.drawEllipse(center, width * 0.55, radius * 0.6)


def _eye(painter: QPainter, center: QPointF, look: Look, *, closed: bool) -> None:
    if closed:
        _line(painter, QColor(look.window), 1.2)
        painter.drawLine(center - QPointF(2.2, 0), center + QPointF(2.2, 0))
        return
    _fill(painter, QColor(look.window))
    painter.drawEllipse(center, 2, 2.6)
    _fill(painter, QColor(look.selected_text))
    painter.drawEllipse(center + QPointF(0.6, -0.9), 0.7, 0.7)


def _imp(painter: QPainter, age: float, area: QRectF, look: Look) -> None:
    """A round spark with two bent antennae that crackles while it hops."""
    yellow = QColor(look.tones[Tone.WARNING])
    hop = abs(sin(age * 3.2)) * 7
    center = QPointF(area.center().x() + 26 * sin(age * 0.9), area.bottom() - 15 - hop)
    x, y = center.x(), center.y()
    _shade_under(painter, x, area.bottom() - 4, 11 - hop * 0.5, look)
    if age < 0.45:  # It arrives as a bolt from above.
        _line(painter, yellow.lighter(130), 2.5)
        top = area.top()
        step = (y - 10 - top) / 4
        painter.drawPolyline(_points(
            (x, top), (x - 7, top + step), (x + 5, top + 2 * step), (x - 4, top + 3 * step),
            (x, y - 10)
        ))  # fmt: skip
    _line(painter, yellow, 1.8)
    for side in (-1, 1):
        painter.drawPolyline(
            _points((x + side * 4, y - 8), (x + side * 9, y - 14), (x + side * 7, y - 16),
                    (x + side * 12, y - 22))
        )  # fmt: skip
    _volume(painter, center, 10, yellow)
    painter.drawEllipse(center, 10, 10)
    _line(painter, QColor(look.window), 2.0)
    painter.drawPolyline(_points((x - 8, y + 5), (x - 4, y + 2), (x, y + 6), (x + 4, y + 2),
                                 (x + 8, y + 5)))  # fmt: skip
    blink = age % 2.2 > 2.05
    for side in (-1, 1):
        _eye(painter, QPointF(x + side * 3.8, y - 2.5), look, closed=blink)
    if int(age * 8) % 3:  # Crackling: it is not there all the time.
        _line(painter, QColor(look.accent), 1.3)
        for side in (-1, 1):
            start = x + side * 13
            painter.drawPolyline(_points((start, y - 6), (start + side * 6, y - 2),
                                         (start + side * 2, y),
                                         (start + side * 9, y + 5)))  # fmt: skip


def _coin_cat(painter: QPainter, age: float, area: QRectF, look: Look) -> None:
    """A cream cat that peeks from the floor and flips a coin."""
    cream = QColor(look.selected_text)
    rise = max(0.0, min(age / 0.9, (STAY - age) / 0.9, 1.0))
    x, y = area.left() + area.width() * 0.3, area.bottom() + 16 - 30 * rise
    _shade_under(painter, x, area.bottom() - 2, 17, look)
    _volume(painter, QPointF(x, y), 14, cream)
    for side in (-1, 1):
        painter.drawPolygon(_points((x + side * 4, y - 9), (x + side * 13, y - 19),
                                    (x + side * 13, y - 4)))  # fmt: skip
    painter.drawEllipse(QPointF(x, y), 14, 12)
    for paw in (-9, 9):
        painter.drawEllipse(QPointF(x + paw, area.bottom() - 1), 4.5, 3.5)
    happy = 2.6 < age < 4.4
    for side in (-1, 1):
        _eye(painter, QPointF(x + side * 5, y - 2), look, closed=happy)
        _line(painter, QColor(look.accent_alt), 0.9)
        for lift in (-2.5, 1.5):
            painter.drawLine(QPointF(x + side * 9, y + 4), QPointF(x + side * 19, y + 4 + lift))
    _line(painter, QColor(look.window), 1.2)
    painter.drawArc(QRectF(x - 4, y + 1, 4, 5), 180 * 16, 180 * 16)
    painter.drawArc(QRectF(x, y + 1, 4, 5), 180 * 16, 180 * 16)
    flight = min(max((age - 1.2) / 1.8, 0.0), 1.0)  # Up from the paw and back.
    place = QPointF(x + 22, area.bottom() - 9 - 42 * sin(pi * flight))
    _coin(painter, place, 6.5, age * 9 if 0 < flight < 1 else 0.0, look)
    glint = (age - 3.0) / 0.8  # The coin has just landed.
    if 0 <= glint < 1:
        color = QColor(look.tones[Tone.WARNING])
        color.setAlphaF(1 - glint)
        _line(painter, color, 1.2)
        for turn in range(6):
            way = QPointF(cos(pi * turn / 3), sin(pi * turn / 3))
            painter.drawLine(place + way * (8 + 6 * glint), place + way * (11 + 8 * glint))


def _slender_cat(painter: QPainter, age: float, area: QRectF, look: Look) -> None:
    """A long cat that strolls across, with a coin hanging from its collar."""
    fur = QColor(look.accent_alt)
    x = area.left() - 30 + (area.width() + 60) * age / STAY
    floor = area.bottom() - 3
    step = sin(age * 6)
    for number in range(1, 6):  # The prints it leaves behind, fading.
        print_color = QColor(look.accent)
        print_color.setAlphaF(0.45 * (1 - number / 6))
        _fill(painter, print_color)
        behind = x - 18 - number * 11
        painter.drawEllipse(QPointF(behind, floor + 0.5 - number % 2), 2.2, 1.3)
    _shade_under(painter, x, floor + 1, 19, look)
    _line(painter, fur, 3.0)
    for base, swing in ((-13, step), (-7, -step), (7, -step), (13, step)):
        painter.drawLine(QPointF(x + base, floor - 10), QPointF(x + base + 3 * swing, floor))
    tail = QPainterPath(QPointF(x - 14, floor - 13))
    wave = sin(age * 2.5) * 5
    tail.cubicTo(QPointF(x - 28, floor - 10), QPointF(x - 30 + wave, floor - 32),
                 QPointF(x - 21 + wave, floor - 34))  # fmt: skip
    _line(painter, fur, 2.6)
    painter.drawPath(tail)
    _volume(painter, QPointF(x, floor - 13), 14, fur)
    painter.drawEllipse(QPointF(x, floor - 13), 16, 6.5)
    head = QPointF(x + 18, floor - 21)
    for side in (-1, 1):
        painter.drawPolygon(_points((head.x() + side * 2, head.y() - 5),
                                    (head.x() + side * 8, head.y() - 13),
                                    (head.x() + side * 7, head.y() - 1)))  # fmt: skip
    painter.drawEllipse(head, 8, 7)
    for side in (-1, 1):  # Half closed: it looks at everyone from above.
        _line(painter, QColor(look.window), 1.3)
        painter.drawLine(head + QPointF(side * 1.5, -0.5), head + QPointF(side * 5, -2))
    _coin(painter, QPointF(head.x() - 2, head.y() + 10), 3.5, age * 2, look)
