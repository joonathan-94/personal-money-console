"""Panel of the console theme: characters that fall at two depths and write the date.

Every character is drawn once, with its glow, in a strip of pictures. A frame only places
those pictures, tints them with one gradient and adds the bright heads on top, so it stays
smooth without keeping the processor busy.
"""

from __future__ import annotations

import random
from calendar import monthrange
from dataclasses import dataclass, field
from datetime import date

from PySide6.QtCore import QElapsedTimer, QPointF, QRect, QRectF, QSize, Qt
from PySide6.QtGui import (
    QColor,
    QFont,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPaintEvent,
    QPen,
    QPixmap,
)
from PySide6.QtWidgets import QSizePolicy, QWidget

from money_console.presentation.formatting import MONTH_NAMES
from money_console.presentation.matrix_effects import FIRST_HUE, LAST_HUE, Animation, wave_hue
from money_console.presentation.motion import motion
from money_console.presentation.palettes import Look
from money_console.presentation.theme import MATRIX_FONTS, is_matrix, shown_look

FRAME_MS = 50
RAIN_LAST_HUE = 0.73  # Violet; a bit further, light on black looks pink.
MIN_HEIGHT = 48
MARGIN = 8  # Aligned with the button under it.
GLYPHS = "ｱｲｳｴｵｶｷｸｹｺｻｼｽｾｿﾀﾁﾂﾃﾄﾅﾆﾇﾈﾉﾊﾋﾌﾍﾎﾏﾐﾑﾒﾓﾔﾕﾖﾗﾘﾜ0123456789$+="
GLOW = 4  # Room for the light around a character, in pixels.
LETTER = QSize(12, 18)  # Cell of the phrase in front of the rain.
FAINTEST = 0.05  # With less light a character cannot be seen, so it is not drawn.
MUTATIONS = 0.02  # Part of the characters that change in each frame.
SURGE_SECONDS = 0.9
# Moments of a phrase, in seconds since the previous one ended.
WRITE, HOLD, ERASE, REST = 5.0, 7.0, 10.5, 12.0
SCRAMBLE = 0.45  # How long each letter looks for its place.


@dataclass(slots=True)
class _Drop:
    column: int
    head: float
    speed: float  # Rows per second.
    length: float


@dataclass(slots=True)
class _Layer:
    """Drops at one distance: the far ones are smaller, slower and dimmer."""

    cell: QSize
    font_pixels: int
    light: float
    speeds: tuple[float, float]
    lengths: tuple[float, float]
    share: float  # Part of the columns with a drop.
    drops: list[_Drop] = field(default_factory=list)
    cells: list[list[int]] = field(default_factory=list)  # The character of each place.
    strip: QPixmap | None = None
    pieces: list[QRectF] = field(default_factory=list)  # Where each character is in the strip.

    def fill(self, area: QSize) -> None:
        columns = area.width() // self.cell.width() + 1
        rows = area.height() // self.cell.height() + 1
        self.cells = [[_any_glyph() for _ in range(rows)] for _ in range(columns)]
        chosen = random.sample(range(columns), max(round(columns * self.share), 1))
        self.drops = [_Drop(column, 0, 0, 0) for column in chosen]
        for drop in self.drops:
            self.start(drop)
            drop.head -= random.uniform(0, rows)  # noqa: S311

    def start(self, drop: _Drop) -> None:
        drop.speed = random.uniform(*self.speeds)  # noqa: S311
        drop.length = random.uniform(*self.lengths)  # noqa: S311
        drop.head = -random.uniform(0, 5)  # noqa: S311

    def move(self, seconds: float) -> None:
        rows = len(self.cells[0])
        busy = {drop.column for drop in self.drops}
        for drop in self.drops:
            drop.head += drop.speed * seconds
            if drop.head - drop.length > rows:
                free = [c for c in range(len(self.cells)) if c not in busy]
                drop.column = random.choice(free or [drop.column])  # noqa: S311
                busy.add(drop.column)
                self.start(drop)
        for _ in range(max(round(len(self.cells) * rows * MUTATIONS), 1)):
            column = random.choice(self.cells)  # noqa: S311
            column[random.randrange(rows)] = _any_glyph()  # noqa: S311


def _any_glyph() -> int:
    return random.randrange(len(GLYPHS))  # noqa: S311


def _font(pixels: int) -> QFont:
    font = QFont(list(MATRIX_FONTS))
    font.setPixelSize(pixels)
    font.setBold(True)
    return font


def _draw_strip(characters: str, cell: QSize, pixels: int, ratio: float, glow: QColor) -> QPixmap:
    """Draw the characters side by side, each with its light around it."""
    width, height = cell.width() + 2 * GLOW, cell.height() + 2 * GLOW
    strip = QPixmap(round(width * len(characters) * ratio), round(height * ratio))
    strip.setDevicePixelRatio(ratio)
    strip.fill(Qt.GlobalColor.transparent)
    painter = QPainter(strip)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    font = _font(pixels)
    painter.setPen(Qt.PenStyle.NoPen)
    for number, character in enumerate(characters):
        path = QPainterPath()
        path.addText(0, 0, font, character)
        box = path.boundingRect()
        center = QPointF((number + 0.5) * width, height / 2)
        painter.save()
        painter.translate(center - box.center())
        for reach, light in ((GLOW * 1.7, 0.1), (GLOW, 0.16), (GLOW / 2, 0.24)):
            color = QColor(glow)
            color.setAlphaF(light)
            pen = QPen(color, reach)
            pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
            painter.strokePath(path, pen)
        painter.fillPath(path, Qt.GlobalColor.white)
        painter.restore()
    painter.end()
    return strip


def _pieces(count: int, cell: QSize, ratio: float) -> list[QRectF]:
    width, height = cell.width() + 2 * GLOW, cell.height() + 2 * GLOW
    return [QRectF(n * width * ratio, 0, width * ratio, height * ratio) for n in range(count)]


class _Phrase:
    """Text whose letters look for their place, stay for a while and go away one by one."""

    def __init__(self, text: str) -> None:
        self.text = text
        self.clock = 0.0
        self._starts = [random.uniform(WRITE, HOLD - SCRAMBLE) for _ in text]  # noqa: S311
        self._ends = [random.uniform(ERASE, REST - SCRAMBLE) for _ in text]  # noqa: S311

    @property
    def is_over(self) -> bool:
        return self.clock >= REST

    @property
    def presence(self) -> float:
        """How much of the text is there, from 0 to 1."""
        shown = min((self.clock - WRITE) / (HOLD - WRITE), (REST - self.clock) / (REST - ERASE))
        return max(0.0, min(shown, 1.0))

    def letter(self, position: int) -> tuple[bool, float]:
        """Return whether a letter is in its place and how much light it has."""
        since, left = self.clock - self._starts[position], self._ends[position] - self.clock
        if since < 0 or left < -SCRAMBLE:
            return False, 0.0
        if since < SCRAMBLE:
            return False, 0.35 + 0.4 * since / SCRAMBLE
        if left < 0:
            return False, 0.6 * (1 + left / SCRAMBLE)
        return True, 1.0


def phrases(today: date) -> tuple[str, ...]:
    month = MONTH_NAMES[today.month - 1][:3].upper()
    days = monthrange(today.year, today.month)[1]
    return (f"{today.day} {month} {today.year}", f"DÍA {today.day} DE {days}", "KAKEIBO")


def rain_hue(position: float) -> float:
    """Return the colors of the line at the top, but staying longer in the greens."""
    share = (wave_hue(position) - FIRST_HUE) / (LAST_HUE - FIRST_HUE)
    return FIRST_HUE + (RAIN_LAST_HUE - FIRST_HUE) * share**1.7


class CodeRain(QWidget):
    """Takes the space the menu leaves free; in the other themes that space stays empty."""

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Expanding)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self._layers = (
            _Layer(QSize(8, 10), 8, 0.45, (3, 7), (8, 16), 1.0),
            _Layer(QSize(11, 13), 12, 1.0, (5, 12), (8, 18), 0.85),
        )
        self._canvas = QPixmap()
        self._glass = QPixmap()
        self._letters = QPixmap()
        self._heads = QPixmap()
        self._drawn_for: tuple[QSize, float, Look] | None = None
        self._turn = 0.0  # Of the colors.
        self._surge = 0.0
        self._phrase_number = 0
        self._phrase = _Phrase("")
        self._clock = QElapsedTimer()
        self.animation = Animation(self, self._advance, FRAME_MS)

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(0, 0)

    def minimumSizeHint(self) -> QSize:  # noqa: N802
        return QSize(0, 0)

    def panel(self) -> QRect:
        """Where the rain falls; empty when there is no room for it or it must not be seen."""
        area = self.rect().adjusted(MARGIN, 2, -MARGIN, 0)
        seen = is_matrix() and motion().enabled and area.height() >= MIN_HEIGHT
        return area if seen else QRect()

    def surge(self) -> None:
        """Let the rain answer to what the person has just done."""
        self._surge = 1.0

    def _advance(self) -> None:
        panel = self.panel()
        if panel.isEmpty():
            return
        self._prepare(panel.size())
        # After a pause, one normal frame instead of a jump.
        seconds = min(self._clock.restart() / 1000, 0.1) if self._clock.isValid() else 0.0
        if not self._clock.isValid():
            self._clock.start()
        self._surge = max(self._surge - seconds / SURGE_SECONDS, 0.0)
        for layer in self._layers:
            layer.move(seconds * (1 + 1.6 * self._surge))
        self._turn = (self._turn + seconds / 24) % 1.0
        self._phrase.clock += seconds
        if self._phrase.is_over or not self._phrase.text:
            texts = phrases(date.today())
            self._phrase = _Phrase(texts[self._phrase_number % len(texts)])
            self._phrase_number += 1
            self._letters = _draw_strip(
                self._phrase.text,
                LETTER,
                15,
                self.devicePixelRatioF(),
                QColor(shown_look().accent),
            )
        self.update(panel)

    def _prepare(self, size: QSize) -> None:
        """Draw once what does not change from one frame to the next."""
        ratio, look = self.devicePixelRatioF(), shown_look()
        if self._drawn_for == (size, ratio, look):
            return
        self._drawn_for = (size, ratio, look)
        for layer in self._layers:
            layer.strip = _draw_strip(
                GLYPHS, layer.cell, layer.font_pixels, ratio, QColor(Qt.GlobalColor.white)
            )
            layer.pieces = _pieces(len(GLYPHS), layer.cell, ratio)
            layer.fill(size)
        near = self._layers[-1]
        self._heads = _draw_strip(GLYPHS, near.cell, near.font_pixels, ratio, QColor(look.text))
        self._canvas = QPixmap(size * ratio)
        self._canvas.setDevicePixelRatio(ratio)
        self._glass = _draw_glass(size, ratio, look)
        self._phrase = _Phrase("")

    def paintEvent(self, _event: QPaintEvent) -> None:  # noqa: N802
        panel = self.panel()
        if panel.isEmpty():
            return
        self._prepare(panel.size())
        look = shown_look()
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(look.window))
        painter.drawRoundedRect(panel, look.radius, look.radius)
        self._draw_rain()
        painter.drawPixmap(panel.topLeft(), self._canvas)
        self._draw_phrase(painter, QRectF(panel), look)
        painter.drawPixmap(panel.topLeft(), self._glass)

    def _draw_rain(self) -> None:
        self._canvas.fill(Qt.GlobalColor.transparent)
        painter = QPainter(self._canvas)
        heads = []
        near = self._layers[-1]
        for layer in self._layers:
            light = min(layer.light * (1 + 0.8 * self._surge), 1.0)
            for drop in layer.drops:
                column = layer.cells[drop.column]
                first = int(drop.head)
                x = drop.column * layer.cell.width() - GLOW
                for row in range(min(first, len(column) - 1), -1, -1):
                    left = 1 - (drop.head - row) / drop.length
                    strength = light * left**1.5 if left > 0 else 0
                    if strength < FAINTEST:
                        break
                    painter.setOpacity(strength)
                    y = row * layer.cell.height() - GLOW
                    painter.drawPixmap(QPointF(x, y), layer.strip, layer.pieces[column[row]])
                if layer is near and 0 <= first < len(column):
                    # The light of a head grows as it enters its place.
                    y = first * layer.cell.height() - GLOW
                    piece = near.pieces[column[first]]
                    heads.append((QPointF(x, y), piece, 1 - 0.6 * (drop.head - first)))
        # One gradient colors everything, with the same colors as the line at the top.
        painter.setOpacity(1.0)
        painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceIn)
        size = self._canvas.deviceIndependentSize()
        colors = QLinearGradient(0, 0, size.width(), size.height() * 0.8)
        for step in range(7):
            color = QColor.fromHsvF(rain_hue(self._turn + step / 14), 0.62, 1.0)
            colors.setColorAt(step / 6, color)
        painter.fillRect(QRectF(0, 0, size.width(), size.height()), colors)
        painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)
        for place, piece, light in heads:
            painter.setOpacity(light)
            painter.drawPixmap(place, self._heads, piece)
        painter.end()

    def _draw_phrase(self, painter: QPainter, area: QRectF, look: Look) -> None:
        presence = self._phrase.presence
        if presence <= 0:
            return
        count = len(self._phrase.text)
        left = area.center().x() - count * LETTER.width() / 2
        top = area.center().y() - LETTER.height() / 2
        # The rain goes dark behind the letters, so they can be read.
        shade = QColor(look.window)
        band = QLinearGradient(0, top - 12, 0, top + LETTER.height() + 12)
        for position, dark in ((0, 0.0), (0.3, 0.86), (0.7, 0.86), (1, 0.0)):
            shade.setAlphaF(dark * presence)
            band.setColorAt(position, shade)
        painter.fillRect(QRectF(area.left(), top - 12, area.width(), LETTER.height() + 24), band)
        near = self._layers[-1]
        letters = _pieces(count, LETTER, self._letters.devicePixelRatio())
        for position in range(count):
            in_place, light = self._phrase.letter(position)
            if light <= 0 or self._phrase.text[position] == " ":
                continue
            painter.setOpacity(light)
            x = left + position * LETTER.width()
            if in_place:
                painter.drawPixmap(QPointF(x - GLOW, top - GLOW), self._letters, letters[position])
            else:
                piece = near.pieces[_any_glyph()]
                painter.drawPixmap(QPointF(x - GLOW, top - GLOW + 2), self._heads, piece)
        painter.setOpacity(1.0)


def _draw_glass(size: QSize, ratio: float, look: Look) -> QPixmap:
    """Draw what is in front of the rain: shaded ends, the lines of a screen and its frame."""
    glass = QPixmap(size * ratio)
    glass.setDevicePixelRatio(ratio)
    glass.fill(Qt.GlobalColor.transparent)
    painter = QPainter(glass)
    area = QRectF(0, 0, size.width(), size.height())
    solid, clear = QColor(look.window), QColor(look.window)
    clear.setAlpha(0)
    shade = min(26 / size.height(), 0.3)
    ends = QLinearGradient(area.topLeft(), area.bottomLeft())
    for position, color in ((0, solid), (shade, clear), (1 - shade, clear), (1, solid)):
        ends.setColorAt(position, color)
    painter.fillRect(area, ends)
    line = QColor(look.window)
    line.setAlphaF(0.22)
    for y in range(0, size.height(), 3):
        painter.fillRect(QRectF(0, y, size.width(), 1), line)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(QPen(QColor(look.border), 1))
    painter.drawRoundedRect(area.adjusted(0.5, 0.5, -0.5, -0.5), look.radius, look.radius)
    painter.setPen(QPen(QColor(look.accent), 2))
    box, reach = area.adjusted(1, 1, -1, -1), 9
    for x, side in ((box.left(), 1), (box.right(), -1)):
        for y, way in ((box.top(), 1), (box.bottom(), -1)):
            painter.drawLine(QPointF(x, y), QPointF(x + side * reach, y))
            painter.drawLine(QPointF(x, y), QPointF(x, y + way * reach))
    painter.end()
    return glass
