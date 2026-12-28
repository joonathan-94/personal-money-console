"""Short notices over the content, where people are already looking."""

from __future__ import annotations

from PySide6.QtCore import (
    QEasingCurve,
    QEvent,
    QObject,
    QPoint,
    Qt,
    QTimer,
    QVariantAnimation,
)
from PySide6.QtGui import QAccessible, QAccessibleEvent
from PySide6.QtWidgets import QFrame, QGraphicsOpacityEffect, QHBoxLayout, QLabel, QWidget

from money_console.presentation.motion import motion
from money_console.presentation.palettes import Tone
from money_console.presentation.theme import ToneLabel

MIN_MS = 4000
MS_PER_LETTER = 70  # Long notices stay longer.
SLIDE_MS = 200
SLIDE = 12
TOP = 14
MAX_WIDTH = 460


class Toast(QFrame):
    """One notice at a time; it lets the mouse through and leaves by itself.

    It is shown at the top of `area`, but beside it and not inside: the transitions of
    what is there would cover it.
    """

    def __init__(self, parent: QWidget, area: QWidget) -> None:
        super().__init__(parent)
        self._area = area
        self.setObjectName("toast")
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.sign_label = ToneLabel(Tone.POSITIVE, "✓", self)
        self.sign_label.setWordWrap(False)
        self.text_label = QLabel(self)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(14, 9, 16, 9)
        layout.setSpacing(10)
        layout.addWidget(self.sign_label)
        layout.addWidget(self.text_label, 1)

        self._shown = 0.0
        self._effect = QGraphicsOpacityEffect(self)
        self.setGraphicsEffect(self._effect)
        self._slide = QVariantAnimation(self)
        self._slide.setDuration(SLIDE_MS)
        self._slide.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._slide.valueChanged.connect(self._move)
        self._slide.finished.connect(self._finish)
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self.dismiss)
        area.installEventFilter(self)
        self.hide()

    @property
    def text(self) -> str:
        """The notice on screen, or nothing."""
        return self.text_label.text() if self._timer.isActive() else ""

    def show_message(self, text: str, tone: Tone = Tone.POSITIVE) -> None:
        self.sign_label.setText("✓" if tone is Tone.POSITIVE else "!")
        self.sign_label.set_tone(tone)
        self.setProperty("warning", tone is not Tone.POSITIVE)
        self.style().unpolish(self)
        self.style().polish(self)
        self.text_label.setText(text)
        self.setAccessibleName(text)
        self._fit()
        self.show()
        self.raise_()
        QAccessible.updateAccessibility(QAccessibleEvent(self, QAccessible.Event.Alert))
        self._timer.start(max(MIN_MS, len(text) * MS_PER_LETTER))
        self._go(1.0)

    def dismiss(self) -> None:
        self._timer.stop()
        self._go(0.0)

    def _go(self, target: float) -> None:
        self._slide.stop()
        if not motion().enabled:
            self._move(target)
            self._finish()
            return
        self._slide.setStartValue(self._shown)
        self._slide.setEndValue(target)
        self._slide.start()

    def _move(self, shown: float) -> None:
        self._shown = shown
        self._effect.setEnabled(shown < 1.0)  # At rest it is painted as any other widget.
        self._effect.setOpacity(shown)
        left = max((self._area.width() - self.width()) // 2, 0)
        place = QPoint(left, round(TOP - SLIDE * (1.0 - shown)))
        self.move(self._area.mapTo(self.parentWidget(), place))

    def _finish(self) -> None:
        if self._shown == 0.0:
            self.hide()

    def _fit(self) -> None:
        """Take one line when it fits, and as many as needed otherwise."""
        room = min(MAX_WIDTH, self._area.width() - 40)
        self.text_label.setWordWrap(False)
        width = self.sizeHint().width()
        if width > room:
            self.text_label.setWordWrap(True)
            width = room
        height = self.layout().totalHeightForWidth(width) if width == room else -1
        self.resize(width, height if height > 0 else self.sizeHint().height())
        self._move(self._shown)

    def eventFilter(self, _watched: QObject, event: QEvent) -> bool:  # noqa: N802
        if event.type() == QEvent.Type.Resize and self.isVisible():
            self._fit()
        return False
