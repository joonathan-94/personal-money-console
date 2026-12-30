"""Three shadows of the console theme that keep the month company: start, middle and end.

The one of the current third floats and looks around, those of the past keep watch and
those still to come sleep. They wake up under the mouse and vanish when clicked. Those
awake follow the pointer with their eyes, strike a pose now and then, and every so often a
spark runs from the first to the current one, as if each turned into the next.

Whoever prefers other figures can leave their own pictures, `1.png` to `3.png`, in the
`sombras` folder next to the settings. They are never part of the program.
"""

from __future__ import annotations

from calendar import monthrange
from datetime import date
from math import pi, sin
from pathlib import Path

from PySide6.QtCore import QEvent, QPointF, QRectF, QSize, Qt
from PySide6.QtGui import (
    QColor,
    QCursor,
    QMouseEvent,
    QPainter,
    QPaintEvent,
    QPen,
    QPixmap,
    QShowEvent,
)
from PySide6.QtWidgets import QSizePolicy, QWidget

from money_console.presentation.matrix_effects import Animation
from money_console.presentation.motion import motion
from money_console.presentation.shadow_creatures import BOX, Pose, draw_creature
from money_console.presentation.theme import is_matrix, shown_look

SIDE = 34  # No taller than the button next to it, so the header keeps its height.
GAP = 4
STAGES = 3
FRAME_MS = 50
BLINK_EVERY, BLINK = 4.6, 0.22  # Seconds.
TRICK = 1.4  # Seconds that a clicked shadow takes to vanish and come back.
PAST_OPACITY, FUTURE_OPACITY = 0.45, 0.3
REACH = 260  # Pixels to a side at which the eyes are as turned as they can.
POSE_EVERY, POSE = 8.0, 1.2
POSES = ("tilt", "wink", "hop")
EVOLVE_EVERY, EVOLVE_STEP, FLASH = 30.0, 0.55, 0.8


def month_stage(day: date) -> int:
    """Return 0, 1 or 2: which third of its month a day belongs to."""
    return (day.day - 1) * STAGES // monthrange(day.year, day.month)[1]


def blink(time: float) -> float:
    """Return how open the eyes are: they close and open again now and then."""
    into = time % BLINK_EVERY - (BLINK_EVERY - BLINK)
    return 1.0 if into < 0 else abs(1 - 2 * into / BLINK)


def pose_at(time: float) -> tuple[str | None, float]:
    """Return the pose struck at a moment, and how far into it, from 0 to 1."""
    number, into = divmod(time, POSE_EVERY)
    since = into - (POSE_EVERY - POSE)
    if since < 0:
        return None, 0.0
    return POSES[int(number) % len(POSES)], since / POSE


def flash_at(time: float, stage: int, current: int) -> float:
    """Return how lit a shadow is while the spark passes by, from 0 to 1."""
    since = time % EVOLVE_EVERY - (EVOLVE_EVERY - 3.0) - stage * EVOLVE_STEP
    if stage > current or not 0 <= since < FLASH:
        return 0.0
    return sin(pi * since / FLASH)


class MonthShadows(QWidget):
    """Draws the three shadows, with the one of the current third of the month awake."""

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self._time = 0.0
        self._hovered: int | None = None
        self._tongue = 0.0
        self._trick: tuple[int, float] | None = None  # Which one, and since when.
        self._gaze = 0.0
        self._pictures: dict[int, QPixmap] = {}
        self.setMouseTracking(True)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self.animation = Animation(self, self._advance, FRAME_MS)
        self.sync_theme()

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(SIDE * STAGES + GAP * (STAGES - 1), SIDE)

    def use_pictures(self, folder: Path) -> None:
        """Show the pictures of this folder in place of the shadows that are drawn."""
        found = {stage: QPixmap(str(folder / f"{stage + 1}.png")) for stage in range(STAGES)}
        self._pictures = {stage: image for stage, image in found.items() if not image.isNull()}
        self.update()

    def sync_theme(self) -> None:
        self.setVisible(is_matrix())

    def showEvent(self, event: QShowEvent) -> None:  # noqa: N802
        super().showEvent(event)
        today = date.today()
        text = f"Día {today.day} de {monthrange(today.year, today.month)[1]} del mes"
        self.setToolTip(text)
        self.setAccessibleName(text)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        self._hover(min(int(event.position().x() // (SIDE + GAP)), STAGES - 1))

    def leaveEvent(self, event: QEvent) -> None:  # noqa: N802
        super().leaveEvent(event)
        self._hover(None)

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton and motion().enabled:
            stage = min(int(event.position().x() // (SIDE + GAP)), STAGES - 1)
            self._trick = (stage, self._time)

    def paintEvent(self, _event: QPaintEvent) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        current = month_stage(date.today())
        for stage in range(STAGES):
            painter.save()
            painter.translate(stage * (SIDE + GAP), 0)
            painter.scale(SIDE / BOX, SIDE / BOX)
            self._draw(painter, stage, current)
            painter.restore()

    def _draw(self, painter: QPainter, stage: int, current: int) -> None:
        awake = stage == current or stage == self._hovered
        time = self._time + stage * 1.3  # Never two of them at the same time.
        opacity = PAST_OPACITY if stage < current else FUTURE_OPACITY
        struck, part = pose_at(time) if awake else (None, 0.0)
        flash = flash_at(self._time, stage, current)
        pose = Pose(
            time=time if awake else 0.0,
            open=blink(time) if awake else float(stage < current),
            gaze=self._gaze if awake else 0.0,
            tongue=self._tongue if stage == self._hovered else 0.0,
            wink=struck == "wink",
        )
        if awake:
            opacity = 1.0
            painter.translate(0, 2.2 * sin(time * 2))
        opacity += (1 - opacity) * flash
        swell = 1 + 0.14 * flash
        lean = 5 * self._gaze if awake else 0.0
        if struck == "tilt":
            lean += 16 * sin(2 * pi * part)
        elif struck == "hop":
            painter.translate(0, -5 * sin(pi * part))
        painter.translate(BOX / 2, BOX / 2)
        painter.rotate(lean)
        painter.scale(swell, swell)
        painter.translate(-BOX / 2, -BOX / 2)
        if self._trick is not None and self._trick[0] == stage:
            part = (self._time - self._trick[1]) / TRICK
            gone = sin(min(part, 1.0) * 3.14159)  # Out and back.
            opacity *= 1 - gone
            painter.translate(BOX / 2, BOX / 2)
            painter.rotate(360 * part)
            painter.scale(1 - 0.7 * gone, 1 - 0.7 * gone)
            painter.translate(-BOX / 2, -BOX / 2)
        painter.setOpacity(opacity)
        picture = self._pictures.get(stage)
        if picture is None:
            draw_creature(painter, stage, pose, shown_look())
        else:
            painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
            size = picture.size().scaled(BOX, BOX, Qt.AspectRatioMode.KeepAspectRatio)
            area = QRectF(0, 0, size.width(), size.height())
            area.moveCenter(QPointF(BOX / 2, BOX / 2))
            painter.drawPixmap(area, picture, QRectF(picture.rect()))
        if flash > 0:
            _sparkle(painter, flash)

    def _hover(self, stage: int | None) -> None:
        if stage != self._hovered:
            self._hovered = stage
            self._tongue = 0.0
            self.update()

    def _advance(self) -> None:
        self._time += FRAME_MS / 1000
        away = self.mapFromGlobal(QCursor.pos()).x() - self.width() / 2
        self._gaze += (max(-1.0, min(away / REACH, 1.0)) - self._gaze) * 0.25  # Smoothly.
        if self._hovered is not None:
            self._tongue = min(self._tongue + 0.2, 1.0)
        if self._trick is not None and self._time - self._trick[1] >= TRICK:
            self._trick = None
        self.update()


def _sparkle(painter: QPainter, strength: float) -> None:
    """A ring and four sparks around the one that is changing."""
    color = QColor(shown_look().selected_text)
    color.setAlphaF(strength)
    painter.setPen(QPen(color, 1.6))
    painter.setBrush(Qt.BrushStyle.NoBrush)
    center = QPointF(BOX / 2, BOX / 2)
    radius = 10 + 14 * strength
    painter.drawEllipse(center, radius, radius)
    for x, y in ((-1, -1), (1, -1), (-1, 1), (1, 1)):
        spark = center + QPointF(x * 17, y * 17)
        painter.drawLine(spark - QPointF(4 * strength, 0), spark + QPointF(4 * strength, 0))
        painter.drawLine(spark - QPointF(0, 4 * strength), spark + QPointF(0, 4 * strength))
