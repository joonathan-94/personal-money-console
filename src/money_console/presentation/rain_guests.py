"""What shows up in the rain panel from time to time: balls, a grin and the visitors.

Only one of the big ones is on stage at a time, so the panel never gets crowded.
"""

from __future__ import annotations

import math
import random
from dataclasses import dataclass

from PySide6.QtCore import QPointF, QRectF, QSize
from PySide6.QtGui import QPainter

from money_console.presentation.capture_ball import draw_ball
from money_console.presentation.palettes import Look
from money_console.presentation.shadow_creatures import draw_smile
from money_console.presentation.visitors import STAY, VISITORS, draw_visitor

BALL_WAIT = (4.0, 10.0)  # Seconds without a ball falling.
BALL_RADIUS = 6.0
BALL_LIGHT = 0.65  # A detail: it never shines more than the writing.
SMILE_WAIT, SMILE = (14.0, 30.0), 3.5  # Seconds hidden, and seconds showing.
VISIT_WAIT = (12.0, 24.0)  # Seconds without visitors.


@dataclass(slots=True)
class _Falling:
    x: float
    y: float
    speed: float  # Pixels per second.
    turn: float  # Degrees per second.
    angle: float = 0.0


class Guests:
    """Decides who comes and when, and draws them."""

    def __init__(self) -> None:
        self.ball: _Falling | None = None
        self.smile: tuple[float, float, float] | None = None  # x, y and its age.
        self.visit: float | None = None  # Age of the visit under way.
        self.visits = 0  # They take turns.
        self._ball_wait = BALL_WAIT[0]
        self._smile_wait = SMILE_WAIT[0]
        self._visit_wait = VISIT_WAIT[0]

    @property
    def visitor(self) -> str:
        return VISITORS[self.visits % len(VISITORS)]

    @property
    def presence(self) -> float:
        """How much of the stage the visitor takes, from 0 to 1."""
        if self.visit is None:
            return 0.0
        return max(0.0, min(self.visit / 0.8, (STAY - self.visit) / 0.8, 1.0))

    def leave(self) -> None:
        """Forget who is there, for the panel changed its shape."""
        self.ball = self.smile = self.visit = None

    def call(self) -> None:
        """Bring the next visitor now, if nobody is visiting."""
        if self.visit is None:
            self.smile = None
            self.visit = 0.0

    def move(self, seconds: float, size: QSize) -> None:
        self._move_visit(seconds)
        self._move_smile(seconds, size)
        self._move_ball(seconds, size)

    def draw_behind(self, painter: QPainter, panel: QRectF, look: Look) -> None:
        """The grin in the dark and the ball that falls, among the characters."""
        painter.save()
        painter.setClipRect(panel)
        if self.smile is not None:
            x, y, age = self.smile
            strength = 0.7 * math.sin(math.pi * min(age / SMILE, 1.0))
            draw_smile(painter, panel.topLeft() + QPointF(x, y), strength, look)
        if self.ball is not None:
            painter.setOpacity(BALL_LIGHT)
            center = panel.topLeft() + QPointF(self.ball.x, self.ball.y)
            draw_ball(painter, center, BALL_RADIUS, self.ball.angle, look)
        painter.restore()

    def draw_front(self, painter: QPainter, panel: QRectF, look: Look) -> None:
        if self.visit is not None:
            draw_visitor(painter, self.visitor, self.visit, panel, look)

    def _move_visit(self, seconds: float) -> None:
        if self.visit is None:
            self._visit_wait -= seconds
            if self._visit_wait <= 0:
                self.call()
            return
        self.visit += seconds
        if self.visit >= STAY:
            self.visit = None
            self.visits += 1
            self._visit_wait = random.uniform(*VISIT_WAIT)  # noqa: S311

    def _move_smile(self, seconds: float, size: QSize) -> None:
        if self.smile is None:
            self._smile_wait -= seconds
            if self._smile_wait <= 0 and self.visit is None:
                x = random.uniform(24, max(size.width() - 24, 24))  # noqa: S311
                y = random.uniform(20, max(size.height() - 16, 20))  # noqa: S311
                self.smile = (x, y, 0.0)
            return
        x, y, age = self.smile
        self.smile = (x, y, age + seconds)
        if age + seconds >= SMILE:
            self.smile = None
            self._smile_wait = random.uniform(*SMILE_WAIT)  # noqa: S311

    def _move_ball(self, seconds: float, size: QSize) -> None:
        if self.ball is None:
            self._ball_wait -= seconds
            if self._ball_wait <= 0:
                edge = 2 * BALL_RADIUS
                self.ball = _Falling(
                    x=random.uniform(edge, max(size.width() - edge, edge)),  # noqa: S311
                    y=-edge,
                    speed=random.uniform(28, 46),  # noqa: S311
                    turn=random.choice((-1, 1)) * random.uniform(50, 110),  # noqa: S311
                )
            return
        self.ball.y += self.ball.speed * seconds
        self.ball.angle += self.ball.turn * seconds
        if self.ball.y > size.height() + BALL_RADIUS:
            self.ball = None
            self._ball_wait = random.uniform(*BALL_WAIT)  # noqa: S311
