"""Decorations of the console theme. They never cover data and stop when nobody sees them."""

from __future__ import annotations

import random

from PySide6.QtCore import (
    QEasingCurve,
    QEvent,
    QModelIndex,
    QObject,
    QRect,
    QRectF,
    QSize,
    Qt,
    QTimer,
    QVariantAnimation,
)
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPaintEvent, QPalette, QShowEvent
from PySide6.QtWidgets import (
    QListWidget,
    QListWidgetItem,
    QSizePolicy,
    QStyledItemDelegate,
    QStyleOptionViewItem,
    QWidget,
)

from money_console.presentation.motion import motion
from money_console.presentation.theme import (
    NAVIGATION_INSET,
    Heading,
    is_light,
    is_matrix,
    scaled,
    shown_look,
)

FRAME_MS = 80
CAPTION_HEIGHT = 22
CAPTION_FACTOR = 0.94  # Smaller than the sections, never too small to read.
SELECT_MS = 220
STRETCH_MS = 320
DECODE_MS = 450
SCRAMBLED = "01#$%&*+=<>/"
MARK_WIDTH = 3
CAPTION_ROLE = Qt.ItemDataRole.UserRole
FIRST_HUE, LAST_HUE = 0.38, 0.76  # From green to violet, through cyan and blue.
WAVE_STEP = 0.004  # A full turn of the colors takes about 20 seconds.


class Animation(QObject):
    """Calls `advance` while its widget is visible, its theme is on and motion is allowed.

    `console` tells whether that theme is the console one, any of the others or, with
    None, every theme.
    """

    def __init__(
        self,
        widget: QWidget,
        advance: object,
        interval: int = FRAME_MS,
        console: bool | None = True,
    ) -> None:
        super().__init__(widget)
        self._widget = widget
        self._console = console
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
        themed = self._console is None or is_matrix() is self._console
        if motion().enabled and themed and visible:
            if not self._timer.isActive():
                self._timer.start()
        else:
            self._timer.stop()

    def eventFilter(self, _watched: QObject, event: QEvent) -> bool:  # noqa: N802
        if event.type() in (QEvent.Type.Show, QEvent.Type.Hide, QEvent.Type.StyleChange):
            # The state of the window is only up to date once the event has been handled.
            QTimer.singleShot(0, self, self.sync)
        return False


class CaptionDelegate(QStyledItemDelegate):
    """Draws the name of a group above its first section, inside the same row.

    Captions are not rows of their own, so each row is still one section.
    """

    def __init__(self, parent: QWidget, indent: int) -> None:
        super().__init__(parent)
        self._indent = indent

    def sizeHint(self, option: QStyleOptionViewItem, index: QModelIndex) -> QSize:  # noqa: N802
        size = super().sizeHint(option, index)
        return size + QSize(0, scaled(CAPTION_HEIGHT)) if index.data(CAPTION_ROLE) else size

    def paint(self, painter: QPainter, option: QStyleOptionViewItem, index: QModelIndex) -> None:
        caption = index.data(CAPTION_ROLE)
        if caption:
            area = QRect(option.rect)
            area.setHeight(scaled(CAPTION_HEIGHT))
            painter.save()
            font = painter.font()
            font.setPointSizeF(font.pointSizeF() * CAPTION_FACTOR)
            painter.setFont(font)
            painter.setPen(option.palette.color(QPalette.ColorRole.PlaceholderText))
            painter.drawText(
                area.adjusted(self._indent, 0, 0, -3),
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignBottom,
                caption,
            )
            painter.restore()
            option = QStyleOptionViewItem(option)
            option.rect = option.rect.adjusted(0, scaled(CAPTION_HEIGHT), 0, 0)
        super().paint(painter, option, index)


class Navigation(QListWidget):
    """Menu of sections whose mark slides to the current one. It only takes what it needs."""

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.setObjectName("navigation")
        self.setItemDelegate(CaptionDelegate(self, indent=14))
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Maximum)
        # A wide font must shorten a name, not add a bar that covers the last one.
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._mark = QRectF()  # Relative to the first section, so scrolling does not matter.
        self._from = QRectF()
        self._slide = QVariantAnimation(self)
        self._slide.setStartValue(0.0)
        self._slide.setEndValue(1.0)
        self._slide.valueChanged.connect(self._move_mark)
        self.currentRowChanged.connect(self._select)

    def add_section(self, title: str, caption: str = "") -> None:
        item = QListWidgetItem(title, self)
        if caption:
            item.setData(CAPTION_ROLE, caption)
            item.setData(Qt.ItemDataRole.AccessibleDescriptionRole, caption)

    def sizeHint(self) -> QSize:  # noqa: N802
        around = 2 * self.spacing()
        rows = sum(self.sizeHintForRow(row) + around for row in range(self.count()))
        return QSize(super().sizeHint().width(), rows + around)

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802
        self._paint_mark()
        super().paintEvent(event)

    def mark_area(self) -> QRectF:
        """Where the mark of the current section belongs, without the name of its group."""
        item = self.currentItem()
        if item is None:
            return QRectF()
        area = self.visualItemRect(item).translated(0, self.verticalOffset())
        if item.data(CAPTION_ROLE):
            area.setTop(area.top() + scaled(CAPTION_HEIGHT))
        return QRectF(area.adjusted(NAVIGATION_INSET, 0, -NAVIGATION_INSET, 0))

    def _select(self, _row: int) -> None:
        self._slide.stop()
        if motion().enabled and self.isVisible() and not self._mark.isEmpty():
            self._from = QRectF(self._mark)
            self._slide.setDuration(STRETCH_MS if is_light() else SELECT_MS)
            self._slide.start()
        self.viewport().update()

    def _move_mark(self, progress: float) -> None:
        start, end = self._from, self.mark_area()
        lead = trail = QEasingCurve(QEasingCurve.Type.OutCubic).valueForProgress(progress)
        if is_light():  # The front edge arrives first and the mark stretches on its way.
            trail = QEasingCurve(QEasingCurve.Type.InOutCubic).valueForProgress(progress)
        down = end.top() > start.top()
        top = start.top() + (end.top() - start.top()) * (trail if down else lead)
        bottom = start.bottom() + (end.bottom() - start.bottom()) * (lead if down else trail)
        self._mark = QRectF(end.left(), top, end.width(), bottom - top)
        self.viewport().update()

    def _paint_mark(self) -> None:
        if self._slide.state() != QVariantAnimation.State.Running:
            self._mark = self.mark_area()  # The rows move with the theme and the size.
        look = shown_look()
        area = self._mark.translated(0, -self.verticalOffset())
        painter = QPainter(self.viewport())
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(look.selected))
        painter.drawRoundedRect(area, look.radius // 2, look.radius // 2)
        painter.setBrush(QColor(look.accent_alt if is_matrix() else look.accent))
        line = QRectF(area.left(), area.top() + 7, MARK_WIDTH, area.height() - 14)
        painter.drawRoundedRect(line, MARK_WIDTH / 2, MARK_WIDTH / 2)


class ConsoleHeading(Heading):
    """A title that, in the console theme, is deciphered when its section is opened."""

    def __init__(self, title: str, parent: QWidget) -> None:
        super().__init__(title, parent)
        self._decoding = QVariantAnimation(self)
        self._decoding.setStartValue(0.0)
        self._decoding.setEndValue(1.0)
        self._decoding.setDuration(DECODE_MS)
        self._decoding.valueChanged.connect(self._decode)

    def showEvent(self, event: QShowEvent) -> None:  # noqa: N802
        super().showEvent(event)
        if not event.spontaneous() and is_matrix() and motion().enabled:
            self._decoding.start()

    def _decode(self, progress: float) -> None:
        if not is_matrix() or progress >= 1:
            self._sync_text()
            return
        known = int(len(self._title) * progress)
        rest = (
            " " if letter == " " else random.choice(SCRAMBLED)  # noqa: S311
            for letter in self._title[known:]
        )
        self.setText(f"> {self._title[:known]}{''.join(rest)}_")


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
