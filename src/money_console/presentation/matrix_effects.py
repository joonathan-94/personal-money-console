"""Decorations of the console theme. They never cover data and stop when nobody sees them."""

from __future__ import annotations

import random
from dataclasses import dataclass

from PySide6.QtCore import QEvent, QModelIndex, QObject, QRect, QSize, Qt, QTimer
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPaintEvent, QPalette
from PySide6.QtWidgets import (
    QListWidget,
    QListWidgetItem,
    QStyledItemDelegate,
    QStyleOptionViewItem,
    QWidget,
)

from money_console.presentation.motion import motion
from money_console.presentation.theme import is_matrix

FRAME_MS = 80
CELL_WIDTH = 13
CELL_HEIGHT = 16
TRAIL = 9
MIN_RAIN_HEIGHT = 48
GLYPHS = "ｱｲｳｴｵｶｷｸｹｺｻｼｽｾｿﾀﾁﾂﾃﾄﾅﾆﾇﾈﾉ0123456789$"
CAPTION_HEIGHT = 24
CAPTION_ROLE = Qt.ItemDataRole.UserRole
FIRST_HUE, LAST_HUE = 0.38, 0.76  # From green to violet, through cyan and blue.
WAVE_STEP = 0.004  # A full turn of the colors takes about 20 seconds.


class Animation(QObject):
    """Calls `advance` while its widget is visible, the theme is on and motion is allowed."""

    def __init__(self, widget: QWidget, advance: object, interval: int = FRAME_MS) -> None:
        super().__init__(widget)
        self._widget = widget
        self._timer = QTimer(self)
        self._timer.setInterval(interval)
        self._timer.timeout.connect(advance)
        widget.installEventFilter(self)

    @property
    def is_running(self) -> bool:
        return self._timer.isActive()

    def sync(self) -> None:
        window = self._widget.window()
        visible = self._widget.isVisible() and not window.isMinimized()
        if motion().enabled and is_matrix() and visible:
            if not self._timer.isActive():
                self._timer.start()
        else:
            self._timer.stop()

    def eventFilter(self, _watched: QObject, event: QEvent) -> bool:  # noqa: N802
        if event.type() in (QEvent.Type.Show, QEvent.Type.Hide, QEvent.Type.StyleChange):
            # The state of the window is only up to date once the event has been handled.
            QTimer.singleShot(0, self, self.sync)
        return False


@dataclass(slots=True)
class _Drop:
    row: float
    speed: float


class CaptionDelegate(QStyledItemDelegate):
    """Draws the name of a group above its first section, inside the same row.

    Captions are not rows of their own, so each row is still one section.
    """

    def sizeHint(self, option: QStyleOptionViewItem, index: QModelIndex) -> QSize:  # noqa: N802
        size = super().sizeHint(option, index)
        return size + QSize(0, CAPTION_HEIGHT) if index.data(CAPTION_ROLE) else size

    def paint(self, painter: QPainter, option: QStyleOptionViewItem, index: QModelIndex) -> None:
        caption = index.data(CAPTION_ROLE)
        if caption:
            area = QRect(option.rect)
            area.setHeight(CAPTION_HEIGHT)
            painter.save()
            font = painter.font()
            font.setPointSizeF(font.pointSizeF() * 0.85)
            painter.setFont(font)
            painter.setPen(option.palette.color(QPalette.ColorRole.PlaceholderText))
            painter.drawText(
                area.adjusted(10, 0, 0, -3),
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignBottom,
                caption,
            )
            painter.restore()
            option = QStyleOptionViewItem(option)
            option.rect = option.rect.adjusted(0, CAPTION_HEIGHT, 0, 0)
        super().paint(painter, option, index)


class Navigation(QListWidget):
    """Menu of sections, with falling characters in the free space under it."""

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.setObjectName("navigation")
        self.setItemDelegate(CaptionDelegate(self))
        self._drops: list[_Drop] = []
        self.animation = Animation(self, self._advance)

    def add_section(self, title: str, caption: str = "") -> None:
        item = QListWidgetItem(title, self)
        if caption:
            item.setData(CAPTION_ROLE, caption)
            item.setData(Qt.ItemDataRole.AccessibleDescriptionRole, caption)

    def rain_area(self) -> QRect:
        area = self.viewport().rect()
        if self.count():
            area.setTop(self.visualItemRect(self.item(self.count() - 1)).bottom() + 10)
        return area if area.height() >= MIN_RAIN_HEIGHT else QRect()

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802
        super().paintEvent(event)
        area = self.rain_area()
        if is_matrix() and motion().enabled and event.rect().intersects(area):
            painter = QPainter(self.viewport())
            painter.setClipRect(area)
            self._draw_rain(painter, area)

    def _advance(self) -> None:
        area = self.rain_area()
        if area.isEmpty():
            return
        rows = area.height() // CELL_HEIGHT + TRAIL
        for drop in self._drops:
            drop.row += drop.speed
            if drop.row > rows:
                drop.row = -random.uniform(0, rows)  # noqa: S311
        self.viewport().update(area)

    def _draw_rain(self, painter: QPainter, area: QRect) -> None:
        columns = area.width() // CELL_WIDTH
        rows = area.height() // CELL_HEIGHT + 1
        while len(self._drops) < columns:
            self._drops.append(
                _Drop(random.uniform(-TRAIL, rows), random.uniform(0.25, 0.6))  # noqa: S311
            )
        for column, drop in enumerate(self._drops[:columns]):
            head = int(drop.row)
            for distance in range(TRAIL):
                row = head - distance
                if not 0 <= row < rows:
                    continue
                color = QColor("#c8ffe0") if distance == 0 else QColor("#00c853")
                color.setAlphaF(0.75 if distance == 0 else 0.5 * (1 - distance / TRAIL))
                painter.setPen(color)
                # Each cell keeps its character while the light goes through it.
                glyph = GLYPHS[(column * 31 + row * 17 + column * row) % len(GLYPHS)]
                painter.drawText(
                    area.left() + column * CELL_WIDTH + 4,
                    area.top() + (row + 1) * CELL_HEIGHT,
                    glyph,
                )


def wave_hue(position: float) -> float:
    """Go from the first hue to the last one and back, so the ends of the line always meet."""
    there_and_back = 1 - abs(2 * (position % 1.0) - 1)
    return FIRST_HUE + (LAST_HUE - FIRST_HUE) * there_and_back


class RgbLine(QWidget):
    """Thin line whose colors move slowly from one end to the other."""

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self._offset = 0.0
        self.setFixedHeight(3)
        self.animation = Animation(self, self._advance)
        self.sync_theme()

    def sync_theme(self) -> None:
        self.setVisible(is_matrix())

    def paintEvent(self, _event: QPaintEvent) -> None:  # noqa: N802
        gradient = QLinearGradient(0, 0, self.width(), 0)
        for step in range(9):
            position = step / 8
            hue = wave_hue(self._offset + position)
            gradient.setColorAt(position, QColor.fromHsvF(hue, 0.7, 1.0))
        QPainter(self).fillRect(self.rect(), gradient)

    def _advance(self) -> None:
        self._offset = (self._offset + WAVE_STEP) % 1.0
        self.update()
