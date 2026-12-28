"""Notices that nobody has used the application for a while."""

from __future__ import annotations

import time
from collections.abc import Callable

from PySide6.QtCore import QEvent, QObject, QTimer, Signal
from PySide6.QtWidgets import QApplication

CHECK_MS = 5000
ACTIVITY = (
    QEvent.Type.KeyPress,
    QEvent.Type.MouseButtonPress,
    QEvent.Type.MouseMove,
    QEvent.Type.Wheel,
)


class IdleMonitor(QObject):
    idle = Signal()

    def __init__(self, parent: QObject, clock: Callable[[], float] = time.monotonic) -> None:
        super().__init__(parent)
        self._clock = clock
        self._limit = 0.0
        self._last = clock()
        self._timer = QTimer(self)
        self._timer.setInterval(CHECK_MS)
        self._timer.timeout.connect(self.check)
        QApplication.instance().installEventFilter(self)

    def set_minutes(self, minutes: int) -> None:
        """Zero turns it off."""
        self._limit = minutes * 60
        self.restart()
        if minutes:
            self._timer.start()
        else:
            self._timer.stop()

    def restart(self) -> None:
        self._last = self._clock()

    def check(self) -> None:
        if self._limit and self._clock() - self._last >= self._limit:
            self.restart()
            self.idle.emit()

    def eventFilter(self, _watched: QObject, event: QEvent) -> bool:  # noqa: N802
        if event.type() in ACTIVITY:
            self._last = self._clock()
        return False
