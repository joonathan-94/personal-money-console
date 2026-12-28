from __future__ import annotations

from collections.abc import Callable, Iterator

import pytest

from money_console.application import AppServices
from money_console.bootstrap import AppContext
from money_console.config.settings import load_settings
from money_console.infrastructure.database import DatabaseDiagnostics
from money_console.infrastructure.rate_provider import FakeRateProvider
from money_console.presentation.main_window import MainWindow
from money_console.presentation.palettes import ThemeName, Vision
from money_console.presentation.theme import apply_theme
from money_console.presentation.widgets import FormDialog
from tests.unit.application.fakes import FakeUnitOfWork


@pytest.fixture(autouse=True)
def default_theme(qapp) -> Iterator[None]:
    """Start with a theme, as the application does, and never leave another one."""
    apply_theme(qapp, ThemeName.SYSTEM, Vision())
    yield
    apply_theme(qapp, ThemeName.SYSTEM, Vision())


@pytest.fixture
def context(isolated_paths) -> AppContext:
    uow = FakeUnitOfWork()
    return AppContext(
        paths=isolated_paths,
        settings=load_settings(isolated_paths, env_files=(), environ={}),
        engine=None,
        session_factory=None,
        diagnostics=DatabaseDiagnostics(available=True, message="ok"),
        services=AppServices.build(lambda: uow, FakeRateProvider()),
    )


@pytest.fixture
def window(qtbot, context) -> MainWindow:
    main_window = MainWindow(context)
    qtbot.addWidget(main_window)
    main_window.show()
    qtbot.waitUntil(lambda: not main_window.runner.is_busy)
    return main_window


@pytest.fixture
def settle(qtbot, window) -> Callable[[], None]:
    """Wait until background work and the refreshes it triggers are done."""

    def wait() -> None:
        qtbot.waitUntil(lambda: not window.runner.is_busy)

    return wait


@pytest.fixture
def open_form(window, settle) -> Callable[[], FormDialog]:
    def find() -> FormDialog:
        settle()
        return next(d for d in window.findChildren(FormDialog) if d.isVisible())

    return find
