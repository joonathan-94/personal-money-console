from __future__ import annotations

import subprocess
import sys
import threading
import time

import pytest
from PySide6.QtCore import QTimer

from money_console.presentation.motion import BusyLine, motion
from money_console.presentation.palettes import ThemeName
from money_console.presentation.review_page import ReviewPage
from money_console.presentation.startup import Splash, apply_saved_look
from money_console.presentation.task_runner import TaskRunner
from money_console.presentation.theme import active_theme

pytestmark = pytest.mark.ui


@pytest.fixture
def splash(qtbot, qapp) -> Splash:
    window = Splash()
    qtbot.addWidget(window)
    return window


def test_the_first_window_does_not_wait_for_the_database_libraries() -> None:
    """Importing them takes more than a second with nothing on screen."""
    code = (
        "import sys, money_console.__main__; "
        "print([n for n in ('sqlalchemy', 'alembic', 'pydantic', 'httpx') if n in sys.modules])"
    )
    result = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)  # noqa: S603
    assert result.stdout.strip() == "[]", result.stderr


def test_the_window_keeps_moving_while_something_loads(splash) -> None:
    ticks: list[str] = []
    timer = QTimer()
    timer.timeout.connect(lambda: ticks.append(splash.stage_label.text()))
    timer.start(10)

    def load() -> int:
        time.sleep(0.2)
        return threading.get_ident()

    assert splash.wait_for(load, "Conectando…") != threading.get_ident()
    assert len(ticks) >= 3
    assert set(ticks) == {"Conectando…"}
    assert splash.isVisible(), "The next stage uses the same window."
    splash.leave()
    assert not splash.isVisible()
    assert not splash.line.is_moving


def test_a_failure_while_loading_reaches_who_waits(splash) -> None:
    with pytest.raises(ZeroDivisionError):
        splash.wait_for(lambda: 1 / 0, "Conectando…")


@pytest.mark.parametrize(
    ("content", "theme"),
    [
        ('[ui]\ntheme = "matrix"\n', ThemeName.MATRIX),
        ('[ui]\ntheme = "otro"\n', ThemeName.SYSTEM),
        ('ui = "dark"\n', ThemeName.SYSTEM),
        ("[ui\n", ThemeName.SYSTEM),
        (None, ThemeName.SYSTEM),
    ],
)
def test_it_opens_with_the_theme_of_the_last_time(qapp, tmp_path, content, theme) -> None:
    file = tmp_path / "config.toml"
    if content is not None:
        file.write_text(content, encoding="utf-8")
    apply_saved_look(qapp, file)
    assert active_theme() is theme


@pytest.fixture
def line(qtbot, monkeypatch) -> BusyLine:
    monkeypatch.setattr(motion(), "enabled", True)
    widget = BusyLine(None)
    qtbot.addWidget(widget)
    widget.show()
    return widget


def test_short_loads_do_not_flash(qtbot, line) -> None:
    shown: list[bool] = []
    line.shown.connect(shown.append)
    line.set_busy(True, delay=50)
    line.set_busy(False)
    qtbot.wait(100)
    assert shown == []

    line.set_busy(True, delay=20)
    qtbot.waitUntil(lambda: line.is_moving)
    line.grab()
    line.set_busy(False)
    assert shown == [True, False]


def _block(runner: TaskRunner) -> threading.Event:
    """Keep every worker thread occupied until the event is set."""
    release = threading.Event()
    for _ in range(runner._pool.maxThreadCount()):
        runner.run(lambda: release.wait(5), lambda _result: None, lambda _exc: None)
    return release


def test_what_nobody_needs_does_not_run(qtbot) -> None:
    runner = TaskRunner()
    release, ran = _block(runner), []
    first = runner.run(lambda: ran.append(1), lambda _result: None, lambda _exc: None)
    runner.run(lambda: ran.append(2), lambda _result: None, lambda _exc: None)
    runner.forget(first)
    release.set()
    qtbot.waitUntil(lambda: not runner.is_busy)
    assert ran == [2]
    runner.forget(first)  # Too late, but harmless.


def test_changing_the_month_many_times_only_loads_the_last_one(window, settle, monkeypatch) -> None:
    page = window.page(ReviewPage)
    asked = []
    service, original = page.services.reviews, page.services.reviews.get_period
    monkeypatch.setattr(
        service, "get_period", lambda period, *args: asked.append(period) or original(period, *args)
    )
    release = _block(window.runner)
    for _ in range(10):
        page.previous_button.click()
    release.set()
    settle()
    assert asked == [page.period]


def test_quiet_work_does_not_look_busy(qtbot) -> None:
    runner = TaskRunner()
    changes: list[bool] = []
    runner.busy_changed.connect(changes.append)
    release = threading.Event()
    runner.run(lambda: release.wait(5), lambda _r: None, lambda _e: None, quiet=True)
    assert runner.is_busy, "Closing the application still waits for it."
    runner.run(lambda: None, lambda _r: None, lambda _e: None)
    qtbot.waitUntil(lambda: changes == [True, False])
    release.set()
    qtbot.waitUntil(lambda: not runner.is_busy)
    assert changes == [True, False]
