"""The lucky cat in two more places: peeking at the sign in, and guiding through the manual."""

from __future__ import annotations

from math import pi, sin

from PySide6.QtCore import QPointF, QRect, QRectF, Qt
from PySide6.QtGui import (
    QColor,
    QFontMetrics,
    QMouseEvent,
    QPainter,
    QPainterPath,
    QPaintEvent,
    QPen,
)
from PySide6.QtWidgets import QLineEdit, QWidget

from money_console.presentation.maneki_neko import FRAME_MS, WAVE, cat_style, draw_maneki
from money_console.presentation.matrix_effects import Animation
from money_console.presentation.motion import motion
from money_console.presentation.theme import shown_look

PEEK_SIZE = 30
PEEK_LIGHT = 0.5  # Barely there: it is found, not shown.
NAP_AFTER = 25.0  # Seconds without a new page.
HOP = 0.7  # Seconds that it jumps when a page is opened.
TIP_SECONDS = 9.0
TIPS = (
    "Antes de comprar: ¿puedo vivir sin esto?",
    "Anota el gasto apenas lo hagas; la memoria perdona demasiado.",
    "Aparta el ahorro al recibir el ingreso, no al final del mes.",
    "Espera un día antes de una compra que no tenías pensada.",
    "Pregúntate: ¿lo usaré dentro de un mes?",
    "Revisar el mes enseña más que culparse por un gasto.",
    "Un café no pesa; la costumbre, a veces sí.",
)
# What the guide carries in each part of the manual.
PROPS = {
    "Para empezar": "wave",
    "Día a día": "coin",
    "Planificación": "glasses",
    "Análisis": "lens",
    "Configuración": "gear",
    "Seguridad y datos": "lock",
}


class PeekingCat(QWidget):
    """A small head in a corner that covers its eyes while the password is being typed."""

    def __init__(self, parent: QWidget, secret: QLineEdit) -> None:
        super().__init__(parent)
        self._secret = secret
        self._time = 0.0
        self.covered = 0.0  # 0 looking, 1 with the paws over its eyes.
        self.setFixedSize(PEEK_SIZE, PEEK_SIZE)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.animation = Animation(self, self._advance, FRAME_MS, console=None)

    @property
    def is_hiding(self) -> bool:
        return self._secret.hasFocus() and bool(self._secret.text())

    def paintEvent(self, _event: QPaintEvent) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setOpacity(PEEK_LIGHT)
        scale = PEEK_SIZE / 40
        painter.scale(scale, scale)
        painter.translate(-4, 0)  # Only the head fits: the rest hides below.
        draw_maneki(painter, cat_style(), self._time if motion().enabled else WAVE)
        if self.covered <= 0:
            return
        line = QColor(shown_look().outline)
        fur = QColor(shown_look().surface)
        painter.setPen(QPen(line, 1.4))
        painter.setBrush(fur)
        for side in (-1, 1):  # The paws come up from below.
            painter.drawEllipse(QPointF(24 + side * 6.5, 44 - 23 * self.covered), 5.5, 4.8)

    def _advance(self) -> None:
        self._time += FRAME_MS / 1000
        target = 1.0 if self.is_hiding else 0.0
        self.covered += max(-0.2, min(target - self.covered, 0.2))
        self.update()


class GuideCat(QWidget):
    """Walks as the page is read, carries what its part is about and gives advice."""

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self._time = 0.0
        self._since_page = 0.0
        self._place = 0.0  # Where it is walking to, from 0 to 1, as read in the page.
        self._shown_place = 0.0
        self._tip_until = 0.0
        self._tips = 0
        self.prop = "wave"
        self.setFixedHeight(128)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip("Haz clic para un consejo")
        self.setAccessibleName("Gato de la fortuna: da consejos de Kakeibo")
        self.animation = Animation(self, self._advance, FRAME_MS, console=None)

    @property
    def tip(self) -> str:
        """The advice on screen; empty when there is none."""
        return TIPS[(self._tips - 1) % len(TIPS)] if self._time < self._tip_until else ""

    @property
    def is_napping(self) -> bool:
        return self._since_page > NAP_AFTER and not self.tip

    def open_page(self, part: str) -> None:
        self.prop = PROPS.get(part, "wave")
        self._since_page = 0.0
        self.update()

    def read_to(self, place: float) -> None:
        self._place = max(0.0, min(place, 1.0))
        self._since_page = min(self._since_page, HOP)  # Reading wakes it up.
        if not motion().enabled:
            self._shown_place = self._place
        self.update()

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self._tips += 1
            self._tip_until = self._time + TIP_SECONDS
            self._since_page = 0.0
            self.setAccessibleDescription(self.tip)
            self.update()

    def paintEvent(self, _event: QPaintEvent) -> None:  # noqa: N802
        look = shown_look()
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        floor = self.height() - 3
        left = 4 + (self.width() - 62) * self._shown_place
        painter.setPen(Qt.PenStyle.NoPen)
        trail = QColor(look.accent)
        for x in range(8, int(left), 14):  # Paw prints of the way already read.
            trail.setAlphaF(0.3)
            painter.setBrush(trail)
            painter.drawEllipse(QPointF(x, floor - (x // 14) % 2 * 2), 2.2, 1.6)
        moving = motion().enabled
        hop = 0.0
        if moving and self._since_page < HOP:
            hop = 9 * sin(pi * self._since_page / HOP)
        walking = abs(self._place - self._shown_place) > 0.01
        lean = 7 * sin(self._time * 9) if walking else 0.0
        painter.save()
        painter.translate(left + 24, floor - 28 - hop)
        painter.rotate(lean)
        painter.translate(-24, -28)
        time = self._time if moving else WAVE
        draw_maneki(painter, cat_style(), time, napping=self.is_napping)
        if not self.is_napping:
            _draw_prop(painter, self.prop, time)
        painter.restore()
        if self.is_napping:
            painter.setPen(QColor(look.accent))
            for number in range(3):
                rise = (self._time * 0.4 + number / 3) % 1
                painter.setOpacity(1 - rise)
                painter.drawText(QPointF(left + 40 + 8 * rise, floor - 44 - 24 * rise), "z")
            painter.setOpacity(1.0)
        if self.tip:
            self._draw_tip(painter, left + 24, floor - 60)

    def tip_height(self, metrics: QFontMetrics, width: int, flags: int) -> int:
        """Return what the advice needs, wrapped in lines of that width."""
        return metrics.boundingRect(QRect(0, 0, width, 200), flags, self.tip).height()

    def _draw_tip(self, painter: QPainter, x: float, bottom: float) -> None:
        look = shown_look()
        font = painter.font()
        font.setPointSizeF(max(font.pointSizeF() - 1, 7))
        painter.setFont(font)
        width = self.width() - 8
        flags = Qt.TextFlag.TextWordWrap.value | Qt.AlignmentFlag.AlignCenter.value
        width = self.width() - 8
        height = self.tip_height(painter.fontMetrics(), width - 16, flags)
        bubble = QRectF(4, max(bottom - height - 10, 0), width, height + 10)
        shape = QPainterPath()
        shape.addRoundedRect(bubble, 9, 9)
        tail = QPainterPath(QPointF(x - 6, bubble.bottom() - 1))
        tail.lineTo(x, bubble.bottom() + 7)
        tail.lineTo(x + 6, bubble.bottom() - 1)
        painter.setPen(QPen(QColor(look.outline), 1))
        painter.setBrush(QColor(look.surface))
        painter.drawPath(shape.united(tail))
        painter.setPen(QColor(look.text))
        painter.drawText(bubble.adjusted(8, 0, -8, 0), flags, self.tip)

    def _advance(self) -> None:
        self._time += FRAME_MS / 1000
        self._since_page += FRAME_MS / 1000
        self._shown_place += (self._place - self._shown_place) * 0.15
        self.update()


def _draw_prop(painter: QPainter, prop: str, time: float) -> None:
    """What the cat wears or holds, over its drawing."""
    look = shown_look()
    line, gold = QPen(QColor(look.heading), 1.5), QColor(look.accent)
    painter.setPen(line)
    painter.setBrush(Qt.BrushStyle.NoBrush)
    if prop == "glasses":
        for side in (-1, 1):
            painter.drawEllipse(QPointF(24 + side * 6, 20), 4.6, 4.6)
        painter.drawLine(QPointF(22.6, 19.5), QPointF(25.4, 19.5))
    elif prop == "lens":
        center = QPointF(9 + 2 * sin(time * 1.5), 36)
        painter.drawEllipse(center, 6.5, 6.5)
        painter.drawLine(center + QPointF(4.5, 4.5), center + QPointF(9, 10))
    elif prop == "lock":
        painter.drawArc(QRectF(5.5, 33, 9, 11), 0, 180 * 16)
        painter.setBrush(gold)
        painter.drawRoundedRect(QRectF(3.5, 38, 13, 10), 2, 2)
    elif prop == "gear":
        painter.translate(10, 40)
        painter.rotate(time * 40)
        painter.drawEllipse(QPointF(0, 0), 4.5, 4.5)
        for _ in range(8):
            painter.drawLine(QPointF(0, -4.5), QPointF(0, -7.5))
            painter.rotate(45)
    elif prop == "coin":
        painter.setBrush(gold)
        painter.drawEllipse(QPointF(8, 30 - 4 * abs(sin(time * 2))), 4.5, 4.5)
