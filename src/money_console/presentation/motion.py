"""Short transitions in every theme. The settings and Windows can turn them off."""

from __future__ import annotations

import ctypes
import math
import sys
from collections.abc import Callable

from PySide6.QtCore import (
    QAbstractAnimation,
    QEasingCurve,
    QEvent,
    QObject,
    QParallelAnimationGroup,
    QPoint,
    QPointF,
    QPropertyAnimation,
    QRectF,
    Qt,
    QTimer,
    QVariantAnimation,
    Signal,
)
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPaintEvent, QPalette, QPen, QPixmap
from PySide6.QtWidgets import QApplication, QPushButton, QStackedWidget, QToolButton, QWidget

POPUP_MS = 150
PAGE_MS = 220
RIPPLE_MS = 420
REVEAL_MS = 550
BUSY_MS = 1100
BUSY_DELAY_MS = 250  # Most loads end before, and a flash would only distract.
SLIDE = 8
_POPUP_ANIMATION = "popup_transition"
_SPI_GETCLIENTAREAANIMATION = 0x1042


def system_allows_motion() -> bool:
    """False when "Animation effects" is turned off in Windows."""
    if sys.platform != "win32":
        return True
    enabled = ctypes.c_int(1)
    ctypes.windll.user32.SystemParametersInfoW(
        _SPI_GETCLIENTAREAANIMATION, 0, ctypes.byref(enabled), 0
    )
    return bool(enabled.value)


class _Overlay(QWidget):
    """Paints one animation over a widget, lets the mouse through and removes itself."""

    def __init__(self, parent: QWidget, duration: int) -> None:
        super().__init__(parent)
        self.progress = 0.0
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setGeometry(parent.rect())
        animation = QVariantAnimation(self)
        animation.setStartValue(0.0)
        animation.setEndValue(1.0)
        animation.setDuration(duration)
        animation.setEasingCurve(QEasingCurve.Type.OutCubic)
        animation.valueChanged.connect(self._advance)
        animation.finished.connect(self.deleteLater)
        self.show()
        self.raise_()
        animation.start()

    def _advance(self, value: float) -> None:
        self.progress = value
        self.update()


class PageFade(_Overlay):
    """The picture of the page being left, fading over the new one."""

    def __init__(self, stack: QStackedWidget, picture: QPixmap) -> None:
        self._picture = picture
        super().__init__(stack, PAGE_MS)

    def paintEvent(self, _event: QPaintEvent) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setOpacity(1.0 - self.progress)
        painter.drawPixmap(0, 0, self._picture)


class ThemeReveal(_Overlay):
    """The picture of the previous theme, opened by a circle that shows the new one."""

    def __init__(self, window: QWidget, picture: QPixmap, center: QPoint) -> None:
        self._picture = picture
        self._center = center
        super().__init__(window, REVEAL_MS)

    def paintEvent(self, _event: QPaintEvent) -> None:  # noqa: N802
        corners = (self.rect().topLeft(), self.rect().topRight(), self.rect().bottomRight())
        reach = max(
            math.dist(self._center.toTuple(), corner.toTuple())
            for corner in (*corners, self.rect().bottomLeft())
        )
        radius = reach * self.progress
        outside = QPainterPath()
        outside.addRect(self.rect())
        circle = QPainterPath()
        circle.addEllipse(QPointF(self._center), radius, radius)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setClipPath(outside.subtracted(circle))
        painter.drawPixmap(0, 0, self._picture)
        painter.setClipping(False)
        ring = QColor(self.palette().color(QPalette.ColorRole.Accent))
        ring.setAlphaF(1.0 - self.progress)
        painter.setPen(QPen(ring, 3))
        painter.drawEllipse(QPointF(self._center), radius, radius)


class Ripple(_Overlay):
    """Circle of the accent color that grows from where a button was pressed."""

    def __init__(self, button: QWidget, center: QPointF) -> None:
        self._center = center
        super().__init__(button, RIPPLE_MS)

    def paintEvent(self, _event: QPaintEvent) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        clip = QPainterPath()
        clip.addRoundedRect(self.rect(), 4, 4)
        painter.setClipPath(clip)
        color = QColor(self.palette().color(QPalette.ColorRole.Accent))
        color.setAlphaF(0.45 * (1.0 - self.progress))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(color)
        radius = (self.width() + self.height()) * self.progress
        painter.drawEllipse(self._center, radius, radius)


class BusyLine(QWidget):
    """Thin line that moves while something is taking long enough to be noticed."""

    shown = Signal(bool)

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self._position = 0.0
        self.is_moving = False
        self.setFixedHeight(3)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self._delay = QTimer(self)
        self._delay.setSingleShot(True)
        self._delay.timeout.connect(self._start)
        self._animation = QVariantAnimation(self)
        self._animation.setStartValue(0.0)
        self._animation.setEndValue(1.0)
        self._animation.setDuration(BUSY_MS)
        self._animation.setLoopCount(-1)
        self._animation.setEasingCurve(QEasingCurve.Type.InOutSine)
        self._animation.valueChanged.connect(self._advance)

    def set_busy(self, busy: bool, *, delay: int = BUSY_DELAY_MS) -> None:
        if busy:
            if not self.is_moving:
                self._delay.start(delay) if delay else self._start()
            return
        self._delay.stop()
        self._animation.stop()
        if self.is_moving:
            self.is_moving = False
            self.shown.emit(False)
            self.update()

    def _start(self) -> None:
        self.is_moving = True
        self.shown.emit(True)
        if motion().enabled:
            self._animation.start()
        self.update()

    def _advance(self, value: float) -> None:
        self._position = value
        self.update()

    def paintEvent(self, _event: QPaintEvent) -> None:  # noqa: N802
        if not self.is_moving:
            return  # The space stays, so the content does not jump.
        painter = QPainter(self)
        accent = self.palette().color(QPalette.ColorRole.Accent)
        faint = QColor(accent)
        faint.setAlphaF(0.25)
        painter.fillRect(self.rect(), faint)
        if self._animation.state() != QAbstractAnimation.State.Running:
            return  # Without motion, the line itself is the notice.
        length = self.width() * 0.35
        start = (self.width() + length) * self._position - length
        painter.fillRect(QRectF(start, 0, length, self.height()), accent)


class Motion(QObject):
    """Animates lists, menus, buttons and the change of section of the whole application."""

    def __init__(self, app: QApplication) -> None:
        super().__init__(app)
        self._allowed = system_allows_motion()
        self.enabled = self._allowed
        # Qt unrolls lists and menus from their end, which looks broken.
        app.setEffectEnabled(Qt.UIEffect.UI_AnimateCombo, False)
        app.setEffectEnabled(Qt.UIEffect.UI_AnimateMenu, False)
        app.installEventFilter(self)

    def set_enabled(self, enabled: bool) -> None:
        self.enabled = enabled and self._allowed

    def reveal(self, window: QWidget, center: QPoint, change: Callable[[], None]) -> None:
        """Apply `change` to the look, uncovering it from `center`."""
        if not self.enabled or not window.isVisible():
            change()
            return
        for previous in window.findChildren(ThemeReveal):
            previous.hide()
        picture = window.grab()
        change()
        ThemeReveal(window, picture, center)

    def show_page(self, stack: QStackedWidget, index: int) -> None:
        old = stack.currentWidget()
        if (
            not self.enabled
            or old is None
            or not stack.isVisible()
            or index == stack.currentIndex()
        ):
            stack.setCurrentIndex(index)
            return
        for previous in stack.findChildren(PageFade):
            previous.hide()
        picture = old.grab()
        stack.setCurrentIndex(index)
        PageFade(stack, picture)

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:  # noqa: N802
        kind = event.type()
        if kind not in (QEvent.Type.Show, QEvent.Type.MouseButtonPress) or not self.enabled:
            return False
        if not isinstance(watched, QWidget):
            return False
        if kind == QEvent.Type.Show:
            if watched.windowType() == Qt.WindowType.Popup:
                self._open_popup(watched)
        elif (
            isinstance(watched, QPushButton | QToolButton)
            and watched.isEnabled()
            and event.button() == Qt.MouseButton.LeftButton
        ):
            Ripple(watched, event.position())
        return False

    def _open_popup(self, popup: QWidget) -> None:
        running = popup.findChild(QParallelAnimationGroup, _POPUP_ANIMATION)
        if running is not None:
            running.stop()
        end = popup.pos()
        group = QParallelAnimationGroup(popup)
        group.setObjectName(_POPUP_ANIMATION)
        for name, start, stop in (
            (b"windowOpacity", 0.0, 1.0),
            (b"pos", end - QPoint(0, SLIDE), end),
        ):
            animation = QPropertyAnimation(popup, name, group)
            animation.setStartValue(start)
            animation.setEndValue(stop)
            animation.setDuration(POPUP_MS)
            animation.setEasingCurve(QEasingCurve.Type.OutCubic)
        popup.setWindowOpacity(0.0)
        group.start(QAbstractAnimation.DeletionPolicy.DeleteWhenStopped)


def motion() -> Motion:
    """The transitions of the running application, installed the first time."""
    app = QApplication.instance()
    return app.findChild(Motion) or Motion(app)
