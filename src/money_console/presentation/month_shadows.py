"""Three shadows of the console theme that grow with the month: its start, middle and end."""

from __future__ import annotations

from calendar import monthrange
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from functools import cache
from math import cos, pi, sin

from PySide6.QtCore import QPointF, QSize, Qt
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPaintEvent, QPolygonF, QShowEvent
from PySide6.QtWidgets import QSizePolicy, QWidget

from money_console.presentation.matrix_effects import Animation
from money_console.presentation.theme import MATRIX_COLORS, Tone, is_matrix, shown_look

BOX = 48  # Side of the square where each figure is drawn, before scaling it.
SIDE = 28  # No taller than the button next to it, so the header keeps its height.
GAP = 6
STAGES = 3
BLINK_MS = 160
OPEN_FRAMES = 32  # The eyes close for one frame about every five seconds.
WAITING_OPACITY = 0.22

Points = Sequence[tuple[float, float]]


@dataclass(frozen=True, slots=True)
class _Figure:
    body: QPainterPath
    eyes: QPainterPath
    pupils: QPainterPath
    mouth: QPainterPath
    teeth: QPainterPath
    aura: QPainterPath


def month_stage(day: date) -> int:
    """Return 0, 1 or 2: which third of its month a day belongs to."""
    return (day.day - 1) * STAGES // monthrange(day.year, day.month)[1]


def _path(*shapes: Points) -> QPainterPath:
    path = QPainterPath()
    path.setFillRule(Qt.FillRule.WindingFill)
    for points in shapes:
        path.addPolygon(QPolygonF([QPointF(x, y) for x, y in points]))
        path.closeSubpath()
    return path


def _ellipses(*ellipses: tuple[float, float, float, float]) -> QPainterPath:
    path = QPainterPath()
    path.setFillRule(Qt.FillRule.WindingFill)
    for x, y, width, height in ellipses:
        path.addEllipse(QPointF(x, y), width, height)
    return path


def _mirror(points: Points) -> Points:
    return [(BOX - x, y) for x, y in points]


def _pair(points: Points) -> QPainterPath:
    """The same shape on both sides, joined where they meet."""
    return _path(points).united(_path(_mirror(points)))


def _grin(left: float, top: float, depth: float) -> QPainterPath:
    path = QPainterPath(QPointF(left, top))
    path.quadTo(QPointF(BOX / 2, top + depth * 0.7), QPointF(BOX - left, top))
    path.quadTo(QPointF(BOX / 2, top + depth * 2.4), QPointF(left, top))
    return path


def _mist(inner: float, outer: float, tips: int) -> QPainterPath:
    """Curls around the center that all turn the same way, some longer than others."""

    def at(turn: float, radius: float) -> QPointF:
        angle = 2 * pi * turn / tips
        return QPointF(BOX / 2 + radius * cos(angle), BOX / 2 + 1 + radius * sin(angle))

    path = QPainterPath(at(0, inner))
    for tip in range(tips):
        reach = outer - 2.5 * (tip % 2)
        path.quadTo(at(tip + 0.35, reach + 1), at(tip + 1.05, reach))
        path.quadTo(at(tip + 0.75, inner + 2), at(tip + 1, inner))
    return path


@cache
def _figures() -> tuple[_Figure, _Figure, _Figure]:
    # A ball inside its own mist.
    eyes = _pair([(12, 18), (22.5, 23), (20, 29), (13.5, 28)])
    ball = _Figure(
        body=_ellipses((24, 25, 15, 15)),
        eyes=eyes,
        pupils=eyes.intersected(_ellipses((18, 25, 2.8, 2.8), (30, 25, 2.8, 2.8))),
        mouth=_grin(16, 31, 4.5),
        teeth=_pair([(18, 32.2), (21.5, 33.4), (20.3, 37)]),
        aura=_mist(14, 23, 9),
    )

    # A pointed head with its hands floating apart.
    half = [(24, 11), (19, 9), (11, 2), (12, 12), (4, 14), (9, 19), (5, 24), (11, 26)]
    half += [(15, 33), (24, 41)]
    eyes = _pair([(12, 15), (22.5, 21), (19, 25), (13.5, 23.5)])
    head = _Figure(
        body=_path([*half, *reversed(_mirror(half))]),
        eyes=eyes,
        pupils=eyes.intersected(_ellipses((17.5, 21.5, 2.6, 2.6), (30.5, 21.5, 2.6, 2.6))),
        mouth=_grin(14.5, 27, 5),
        teeth=_pair([(17, 28.4), (20.5, 29.8), (19.4, 33.6)]),
        aura=_pair([(1, 29), (5, 33), (6, 27), (9, 33), (13, 31), (12, 38), (8, 43), (3, 39)]),
    )

    # A round body with pointed ears, spikes on its back and a smile from side to side.
    body = _ellipses((24, 27, 18, 16.5), (15, 43, 6, 3.5), (33, 43, 6, 3.5))
    for spikes in (
        [(7, 1), (6.5, 22), (19, 12)],
        [(16, 6), (15, 14), (24, 13), (24, 6), (20, 10)],
        [(9, 18), (1, 21), (6, 25), (2, 31), (9, 32)],
    ):
        body = body.united(_pair(spikes))
    eyes = _pair([(9.5, 15.5), (22, 22), (18.5, 25.5), (11.5, 24)])
    mouth = _grin(8.5, 26, 7)
    gaps = [[(x, 24), (x + 1.1, 24), (x + 1.1, 45), (x, 45)] for x in (13, 18, 23.45, 28.9, 33.9)]
    wide = _Figure(
        body=body,
        eyes=eyes,
        pupils=eyes.intersected(_ellipses((16.5, 21.5, 2.8, 2.8), (31.5, 21.5, 2.8, 2.8))),
        mouth=mouth,
        teeth=mouth.subtracted(_path(*gaps)),
        aura=QPainterPath(),
    )
    return ball, head, wide


class MonthShadows(QWidget):
    """Lights the shadow of the current third of the month and leaves the others waiting."""

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self._frame = 0
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self.animation = Animation(self, self._advance, BLINK_MS)
        self.sync_theme()

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(SIDE * STAGES + GAP * (STAGES - 1), SIDE)

    def sync_theme(self) -> None:
        self.setVisible(is_matrix())

    def showEvent(self, event: QShowEvent) -> None:  # noqa: N802
        super().showEvent(event)
        today = date.today()
        text = f"Día {today.day} de {monthrange(today.year, today.month)[1]} del mes"
        self.setToolTip(text)
        self.setAccessibleName(text)

    def paintEvent(self, _event: QPaintEvent) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        current = month_stage(date.today())
        for stage, figure in enumerate(_figures()):
            painter.save()
            painter.translate(stage * (SIDE + GAP), 0)
            painter.scale(SIDE / BOX, SIDE / BOX)
            painter.setOpacity(1.0 if stage == current else WAITING_OPACITY)
            closed = stage == current and self._frame == OPEN_FRAMES
            _draw(painter, figure, closed=closed)
            painter.restore()

    def _advance(self) -> None:
        self._frame = (self._frame + 1) % (OPEN_FRAMES + 1)
        if self._frame in (0, OPEN_FRAMES):
            self.update()


def _draw(painter: QPainter, figure: _Figure, *, closed: bool) -> None:
    look = shown_look()
    violet, dark = QColor(look.accent_alt), QColor(look.window)
    mist = QColor(violet)
    mist.setAlphaF(0.4)
    painter.fillPath(figure.aura, mist)
    painter.fillPath(figure.body, violet)
    painter.fillPath(figure.mouth, dark)
    painter.fillPath(figure.teeth, QColor(look.selected_text))
    if not closed:
        painter.fillPath(figure.eyes, dark)
        painter.fillPath(figure.pupils, QColor(MATRIX_COLORS.tones[Tone.NEGATIVE]))
