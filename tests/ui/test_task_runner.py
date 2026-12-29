from __future__ import annotations

import threading

import pytest
from PySide6.QtCore import QObject
from shiboken6 import delete

from money_console.presentation.task_runner import LatestTask, TaskRunner

pytestmark = pytest.mark.ui


def _fail(_value: object) -> None:
    raise AssertionError("This callback should not run.")


def test_work_runs_outside_the_ui_thread_and_returns_to_it(qtbot) -> None:
    runner = TaskRunner()
    delivered: list[tuple[int, int]] = []
    runner.run(threading.get_ident, lambda w: delivered.append((w, threading.get_ident())), _fail)
    assert runner.is_busy
    qtbot.waitUntil(lambda: not runner.is_busy)
    worker_thread, callback_thread = delivered[0]
    assert worker_thread != threading.get_ident()
    assert callback_thread == threading.get_ident()


def test_errors_reach_the_error_callback(qtbot) -> None:
    runner = TaskRunner()
    errors: list[Exception] = []
    runner.run(lambda: 1 / 0, _fail, errors.append)
    qtbot.waitUntil(lambda: bool(errors))
    assert isinstance(errors[0], ZeroDivisionError)


def test_only_the_latest_search_matters(qtbot) -> None:
    runner, owner = TaskRunner(), QObject()
    latest = LatestTask(runner, owner, _fail)
    release = threading.Event()
    delivered: list[str] = []
    latest.run(lambda: release.wait(5) and 1 / 0, _fail)  # Not even its error is told.
    latest.run(lambda: "new", delivered.append)
    release.set()
    qtbot.waitUntil(lambda: not runner.is_busy)
    assert delivered == ["new"]
    latest.run(lambda: "unwanted", delivered.append)
    latest.cancel()
    qtbot.waitUntil(lambda: not runner.is_busy)
    assert delivered == ["new"]


def test_result_is_dropped_when_the_owner_is_gone(qtbot) -> None:
    runner = TaskRunner()
    owner = QObject()
    release = threading.Event()
    runner.run(lambda: release.wait(5), _fail, _fail, owner=owner)
    delete(owner)
    release.set()
    qtbot.waitUntil(lambda: not runner.is_busy)
