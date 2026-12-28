from __future__ import annotations

from collections.abc import Callable
from typing import Any

from PySide6.QtCore import QObject, QRunnable, Qt, QThreadPool, Signal, Slot
from shiboken6 import isValid


class _TaskSignals(QObject):
    finished = Signal(object, object)
    failed = Signal(object, object)


class Task(QRunnable):
    """An operation in the queue; what run() returns, to be able to forget it."""

    def __init__(
        self,
        operation: Callable[[], Any],
        on_success: Callable[[Any], None],
        on_error: Callable[[Exception], None],
        owner: QObject | None,
        quiet: bool,
    ) -> None:
        super().__init__()
        self.setAutoDelete(False)
        self.signals = _TaskSignals()
        self.on_success = on_success
        self.on_error = on_error
        self.owner = owner
        self.quiet = quiet
        self._operation = operation

    def run(self) -> None:
        try:
            result = self._operation()
        except Exception as exc:
            self.signals.failed.emit(self, exc)
        else:
            self.signals.finished.emit(self, result)


class TaskRunner(QObject):
    """Runs use cases in worker threads and delivers their outcome in the UI thread.

    Operations must not touch widgets. Outcomes are dropped when `owner` no longer exists.
    `busy_changed` leaves out the quiet ones, which the user did not ask for.
    """

    busy_changed = Signal(bool)

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._pool = QThreadPool(self)
        self._pool.setMaxThreadCount(4)
        self._active: set[Task] = set()
        self._shows_busy = False

    @property
    def is_busy(self) -> bool:
        return bool(self._active)

    def run(
        self,
        operation: Callable[[], Any],
        on_success: Callable[[Any], None],
        on_error: Callable[[Exception], None],
        *,
        owner: QObject | None = None,
        quiet: bool = False,
    ) -> Task:
        task = Task(operation, on_success, on_error, owner, quiet)
        task.signals.finished.connect(self._handle_finished, Qt.ConnectionType.QueuedConnection)
        task.signals.failed.connect(self._handle_failed, Qt.ConnectionType.QueuedConnection)
        self._active.add(task)
        self._sync_busy()
        self._pool.start(task)
        return task

    def forget(self, task: Task) -> None:
        """Take out of the queue what nobody needs any more; once started, it goes on."""
        if task in self._active and self._pool.tryTake(task):
            self._release(task)

    def wait(self) -> None:
        """Block until running operations end, so no write is cut short on exit."""
        self._pool.waitForDone()

    @Slot(object, object)
    def _handle_finished(self, task: Task, result: object) -> None:
        self._release(task)
        if task.owner is None or isValid(task.owner):
            task.on_success(result)

    @Slot(object, object)
    def _handle_failed(self, task: Task, exc: Exception) -> None:
        self._release(task)
        if task.owner is None or isValid(task.owner):
            task.on_error(exc)

    def _release(self, task: Task) -> None:
        self._active.discard(task)
        self._sync_busy()

    def _sync_busy(self) -> None:
        busy = any(not task.quiet for task in self._active)
        if busy is not self._shows_busy:
            self._shows_busy = busy
            self.busy_changed.emit(busy)
