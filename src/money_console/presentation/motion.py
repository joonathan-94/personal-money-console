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
from PySide6.QtGui import (
    QColor,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPaintEvent,
    QPalette,
    QPen,
    QPixmap,
    QRegion,
)
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QMainWindow,
    QPushButton,
    QStackedWidget,
    QToolButton,
    QWidget,
)

from money_console.presentation.theme import is_light, is_matrix, shown_look

STATE_MS = 130
POPUP_MS = 150
CONTENT_MS = 200
SCRIM_MS = 180
PAGE_MS = 220
UNFOLD_MS = 420
WIPE_MS = 420
FEATHER = 150  # Pixels of the soft edge of a section that unfolds.
COLUMN = 16  # Width of the columns of the console wipe.
RIPPLE_MS = 420
REVEAL_MS = 550
BUSY_MS = 1100
BUSY_DELAY_MS = 250  # Most loads end before, and a flash would only distract.
SLIDE = 8
_POPUP_ANIMATION = "popup_transition"
_SPI_GETCLIENTAREAANIMATION = 0x1042
_DWMWA_WINDOW_CORNER_PREFERENCE, _DWMWA_BORDER_COLOR = 33, 34
_SQUARE_CORNERS, _SMALL_ROUND_CORNERS = 1, 3
_WATCHED = frozenset(
    {
        QEvent.Type.Show,
        QEvent.Type.Enter,
        QEvent.Type.Leave,
        QEvent.Type.MouseButtonPress,
        QEvent.Type.MouseButtonRelease,
        QEvent.Type.KeyRelease,
        QEvent.Type.WindowBlocked,
        QEvent.Type.WindowUnblocked,
    }
)


def system_allows_motion() -> bool:
    """False when "Animation effects" is turned off in Windows."""
    if sys.platform != "win32":
        return True
    enabled = ctypes.c_int(1)
    ctypes.windll.user32.SystemParametersInfoW(
        _SPI_GETCLIENTAREAANIMATION, 0, ctypes.byref(enabled), 0
    )
    return bool(enabled.value)


def _round_corners(popup: QWidget) -> None:
    """Ask Windows 11 for the corners of a list or menu; older versions ignore it."""
    if sys.platform != "win32" or QApplication.platformName() != "windows":
        return
    look = shown_look()
    color = QColor(look.border)
    corners = _SQUARE_CORNERS if look.radius < 6 else _SMALL_ROUND_CORNERS
    for attribute, value in (
        (_DWMWA_WINDOW_CORNER_PREFERENCE, corners),
        (_DWMWA_BORDER_COLOR, color.red() | color.green() << 8 | color.blue() << 16),
    ):
        ctypes.windll.dwmapi.DwmSetWindowAttribute(
            ctypes.c_void_p(int(popup.winId())),
            attribute,
            ctypes.byref(ctypes.c_int(value)),
            ctypes.sizeof(ctypes.c_int),
        )


def _picture_of(widget: QWidget) -> QPixmap:
    """What a widget shows now, without the background behind its rounded corners."""
    ratio = widget.devicePixelRatioF()
    picture = QPixmap(widget.size() * ratio)
    picture.setDevicePixelRatio(ratio)
    picture.fill(Qt.GlobalColor.transparent)
    widget.render(picture, QPoint(), QRegion(), QWidget.RenderFlag.DrawChildren)
    return picture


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
        self.setGeometry(self.parentWidget().rect())  # Its size may be decided after showing it.
        self.update()


class Fade(_Overlay):
    """The picture of what was there before, fading over what is there now."""

    def __init__(self, parent: QWidget, picture: QPixmap, duration: int = CONTENT_MS) -> None:
        self._picture = picture
        super().__init__(parent, duration)

    def paintEvent(self, _event: QPaintEvent) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setOpacity(1.0 - self.progress)
        painter.drawPixmap(0, 0, self._picture)


class PageFade(Fade):
    """The section being left."""


class Unfold(PageFade):
    """In the light theme, the new section opens from the top, like a sheet of paper."""

    def paintEvent(self, _event: QPaintEvent) -> None:  # noqa: N802
        painter = QPainter(self)
        edge = (self.height() + FEATHER) * self.progress
        cover = self.palette().color(QPalette.ColorRole.Window)
        clear = QColor(cover)
        clear.setAlpha(0)
        soft = QLinearGradient(0, edge - FEATHER, 0, edge)
        soft.setColorAt(0, clear)
        soft.setColorAt(1, cover)
        painter.fillRect(self.rect(), soft)
        painter.setOpacity(max(1.0 - 5 * self.progress, 0.0))  # The old one leaves first.
        painter.drawPixmap(0, 0, self._picture)


class CodeWipe(PageFade):
    """In the console theme, the old section falls away in columns, each one at its pace."""

    def paintEvent(self, _event: QPaintEvent) -> None:  # noqa: N802
        painter = QPainter(self)
        ratio = self._picture.devicePixelRatio()
        height = self.height()
        edge = QColor(self.palette().color(QPalette.ColorRole.Accent))
        trail = QColor(edge)
        trail.setAlpha(0)
        for number, left in enumerate(range(0, self.width(), COLUMN)):
            delay = (number * 37 % 11) / 30  # Neighbors start apart, the same every time.
            fallen = min(max((self.progress - delay) / (1 - delay), 0.0), 1.0)
            top = height * fallen
            if top >= height:
                continue
            target = QRectF(left, top, COLUMN, height - top)
            source = QRectF(left * ratio, top * ratio, COLUMN * ratio, (height - top) * ratio)
            painter.drawPixmap(target, self._picture, source)
            if fallen > 0:
                glow = QLinearGradient(0, top - 36, 0, top)
                glow.setColorAt(0, trail)
                edge.setAlphaF(0.75 * (1 - fallen))
                glow.setColorAt(1, edge)
                painter.fillRect(QRectF(left + COLUMN / 2 - 1, top - 36, 2, 36), glow)


class StateFade(Fade):
    """A button or a check box as it was before the mouse or the keyboard changed it."""


class Appear(_Overlay):
    """Uncovers something new from the color of the window."""

    def paintEvent(self, _event: QPaintEvent) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setOpacity(1.0 - self.progress)
        painter.fillRect(self.rect(), self.palette().color(QPalette.ColorRole.Window))


class Scrim(QWidget):
    """Dims the window while a form in front of it waits for an answer."""

    def __init__(self, window: QWidget) -> None:
        super().__init__(window)
        self._strength = 0.0
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        window.installEventFilter(self)
        self._animation = QVariantAnimation(self)
        self._animation.setDuration(SCRIM_MS)
        self._animation.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._animation.valueChanged.connect(self._set_strength)
        self._animation.finished.connect(self._finish)
        self.hide()

    def set_shown(self, shown: bool) -> None:
        if shown:
            self.setGeometry(self.parentWidget().rect())
            self.show()
            self.raise_()
        target = 1.0 if shown else 0.0
        self._animation.stop()
        if not motion().enabled:
            self._set_strength(target)
            self._finish()
            return
        self._animation.setStartValue(self._strength)
        self._animation.setEndValue(target)
        self._animation.start()

    def _set_strength(self, value: float) -> None:
        self._strength = value
        self.update()

    def _finish(self) -> None:
        self.setVisible(self._strength > 0)

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:  # noqa: N802
        if event.type() == QEvent.Type.Resize:
            self.setGeometry(watched.rect())
        return False

    def paintEvent(self, _event: QPaintEvent) -> None:  # noqa: N802
        dark = self.palette().color(QPalette.ColorRole.Window).lightness() < 128
        shade = QColor(Qt.GlobalColor.black)
        shade.setAlphaF((0.5 if dark else 0.24) * self._strength)
        QPainter(self).fillRect(self.rect(), shade)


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
    """Circle that grows from where a button was pressed."""

    def __init__(self, button: QWidget, center: QPointF) -> None:
        self._center = center
        # A button filled with the accent needs another color for it to be seen.
        filled = bool(button.property("primary"))
        role = QPalette.ColorRole.Window if filled else QPalette.ColorRole.Accent
        self._color = button.palette().color(role)
        super().__init__(button, RIPPLE_MS)

    def paintEvent(self, _event: QPaintEvent) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        clip = QPainterPath()
        radius = shown_look().radius
        clip.addRoundedRect(self.rect(), radius, radius)
        painter.setClipPath(clip)
        color = QColor(self._color)
        color.setAlphaF(0.4 * (1.0 - self.progress))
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
    """Animates lists, menus, buttons, checks and changes of content of the whole application."""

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

    def show_page(self, stack: QStackedWidget, page: QWidget) -> None:
        old = stack.currentWidget()
        if not self.enabled or old in (None, page) or not stack.isVisible():
            stack.setCurrentWidget(page)
            return
        for previous in stack.findChildren(PageFade):
            previous.hide()
        picture = old.grab()
        stack.setCurrentWidget(page)
        if is_matrix():
            CodeWipe(stack, picture, WIPE_MS)
        elif is_light():
            Unfold(stack, picture, UNFOLD_MS)
        else:
            PageFade(stack, picture, PAGE_MS)

    def fade_from(self, old: QWidget, new: QWidget) -> None:
        """Turn one widget into another that has just taken its place."""
        if self.enabled and new.isVisible():
            Fade(new, _picture_of(old))

    def fade(self, widget: QWidget) -> None:
        """Turn what a widget shows now into what it will show from here on."""
        if self.enabled and widget.isVisible():
            for previous in widget.findChildren(Fade):
                previous.hide()
            Fade(widget, _picture_of(widget))

    def appear(self, widget: QWidget) -> None:
        """Bring in a widget that has just been shown."""
        if self.enabled and widget.isVisible():
            Appear(widget, CONTENT_MS)

    def finish_popups(self) -> None:
        """Leave no window half open: its opacity may be about to have another use."""
        for window in QApplication.topLevelWidgets():
            for running in window.findChildren(QParallelAnimationGroup, _POPUP_ANIMATION):
                running.setCurrentTime(running.duration())

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:  # noqa: N802
        kind = event.type()
        if kind not in _WATCHED or not isinstance(watched, QWidget):
            return False
        if kind in (QEvent.Type.WindowBlocked, QEvent.Type.WindowUnblocked):
            if isinstance(watched, QMainWindow):
                self._dim(watched, kind == QEvent.Type.WindowBlocked)
        elif kind == QEvent.Type.Show:
            if watched.windowType() == Qt.WindowType.Popup:
                _round_corners(watched)
                if self.enabled:
                    self._open_popup(watched)
        elif self.enabled and watched.isEnabled():
            self._animate_button(watched, event)
        return False

    @staticmethod
    def _dim(window: QMainWindow, blocked: bool) -> None:
        scrim = window.findChild(Scrim)
        if scrim is None and blocked:
            scrim = Scrim(window)
        if scrim is not None:
            scrim.set_shown(blocked)

    @staticmethod
    def _animate_button(widget: QWidget, event: QEvent) -> None:
        kind = event.type()
        is_check = isinstance(widget, QCheckBox)
        if not is_check and not isinstance(widget, QPushButton | QToolButton):
            return
        if kind in (QEvent.Type.Enter, QEvent.Type.Leave):
            # Qt has already changed this flag: draw the button as it was a moment ago.
            under = QWidget.testAttribute(widget, Qt.WidgetAttribute.WA_UnderMouse)
            widget.setAttribute(Qt.WidgetAttribute.WA_UnderMouse, kind == QEvent.Type.Leave)
            picture = _picture_of(widget)
            widget.setAttribute(Qt.WidgetAttribute.WA_UnderMouse, under)
            StateFade(widget, picture, STATE_MS)
        elif is_check:
            if kind != QEvent.Type.MouseButtonPress:  # It changes when released.
                StateFade(widget, _picture_of(widget), STATE_MS)
        elif kind == QEvent.Type.MouseButtonPress and event.button() == Qt.MouseButton.LeftButton:
            Ripple(widget, event.position())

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
