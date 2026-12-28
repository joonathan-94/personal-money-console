"""Options that help to read, in any theme."""

from __future__ import annotations

import pytest
from PySide6.QtGui import QFontInfo
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QHeaderView,
    QLabel,
    QPushButton,
    QStatusBar,
    QTableView,
)

from money_console.config.settings import load_settings
from money_console.presentation.dashboard_page import DashboardPage
from money_console.presentation.main_window import MainWindow
from money_console.presentation.matrix_effects import Navigation
from money_console.presentation.movements_page import MovementsPage
from money_console.presentation.palettes import TextSize, ThemeName, Vision
from money_console.presentation.startup import apply_saved_look
from money_console.presentation.theme import active_theme, active_vision, shown_look

pytestmark = pytest.mark.ui


def _saved(context):
    return load_settings(context.paths, env_files=(), environ={}).ui


def test_texts_grow_everywhere_and_come_back(window, context, qtbot) -> None:
    page = window.page(DashboardPage)
    parts = [
        window.theme_button,
        window.navigation,
        page.findChild(QLabel, "heading"),
        page.accounts_table,
        page.accounts_table.horizontalHeader(),
        page.total_tile.value_label,
    ]

    def sizes() -> list[float]:
        QApplication.processEvents()
        return [part.font().pointSizeF() for part in parts]

    normal, width = sizes(), window.sidebar.width()
    window.text_actions[TextSize.EXTRA].trigger()
    assert sizes() == pytest.approx([1.34 * size for size in normal], abs=0.1)
    assert window.sidebar.width() > width
    assert _saved(context).text_size == "extra"
    window.set_theme(ThemeName.DARK)
    assert sizes() == pytest.approx([1.34 * size for size in normal], abs=0.1)
    window.text_actions[TextSize.NORMAL].trigger()
    assert sizes() == pytest.approx(normal, abs=0.1)
    assert window.sidebar.width() == width


def _fonts(window: MainWindow) -> list[tuple[str, float, str]]:
    window.page(MovementsPage)
    QApplication.processEvents()
    kinds = (QLabel, QPushButton, QComboBox, QHeaderView, QTableView, Navigation, QStatusBar)
    return [
        (type(part).__name__, round(part.font().pointSizeF(), 1), QFontInfo(part.font()).family())
        for kind in kinds
        for part in window.findChildren(kind)
    ]


def test_after_any_change_the_fonts_are_those_of_a_new_window(window, context, qtbot) -> None:
    for theme, size in (
        (ThemeName.LIGHT, TextSize.EXTRA),
        (ThemeName.DARK, TextSize.EXTRA),
        (ThemeName.MATRIX, TextSize.EXTRA),
        (ThemeName.MATRIX, TextSize.LARGE),
        (ThemeName.LIGHT, TextSize.LARGE),
        (ThemeName.MATRIX, TextSize.NORMAL),
    ):
        window.set_vision(text_size=size)
        window.set_theme(theme)
        new = MainWindow(context)
        qtbot.addWidget(new)
        new.show()
        assert _fonts(window) == _fonts(new), (theme, size)
        # Windows has a size of its own for these parts, and both windows could take it.
        whole = round(QApplication.font().pointSizeF(), 1)
        parts = {"RecordTable", "QHeaderView", "Navigation", "QStatusBar"}
        sizes = {points for name, points, _family in _fonts(new) if name in parts}
        assert sizes == {whole}, (theme, size)
        new.close()


def test_shortcuts_change_the_size_step_by_step(window) -> None:
    seen = []
    for step in (1, 1, 1, -1, -1, -1):
        window._step_text(step)
        seen.append(active_vision().text_size.value)
    assert seen == ["large", "extra", "extra", "large", "normal", "normal"]


def test_large_texts_scroll_instead_of_growing_the_window(window, qtbot, settle) -> None:
    room = window.section_area.minimumSizeHint()
    scroll = window.section_area.verticalScrollBar()
    window.resize(window.minimumSizeHint())
    settle()
    assert scroll.maximum() == 0, "With normal texts, a section always fits."
    home = window.page(DashboardPage)
    assert home._columns == 3
    window.set_vision(text_size=TextSize.EXTRA)
    settle()
    home.welcome.hide()
    home.content.show()
    qtbot.waitUntil(lambda: scroll.maximum() > 0, timeout=2000)
    # The empty simulated data hides the content, whose cards need two columns.
    assert home._columns == 2
    assert window.section_area.minimumSizeHint().height() <= room.height()
    window.set_vision(text_size=TextSize.NORMAL)
    settle()
    qtbot.waitUntil(lambda: scroll.maximum() == 0, timeout=2000)
    assert home._columns == 3


def test_contrast_and_warm_tones_work_with_every_theme(window, context) -> None:
    window.set_theme(ThemeName.LIGHT)
    before = shown_look()
    window.contrast_action.trigger()
    window.warm_action.trigger()
    assert active_vision() == Vision(high_contrast=True, warm=True)
    assert shown_look().border != before.border and shown_look().window != before.window
    window.set_theme(ThemeName.MATRIX)
    assert active_vision() == Vision(high_contrast=True, warm=True)
    ui = _saved(context)
    assert (ui.high_contrast, ui.warm_colors, ui.theme) == (True, True, "matrix")
    window.contrast_action.trigger()
    window.warm_action.trigger()
    window.set_theme(ThemeName.LIGHT)
    assert shown_look() == before


def test_the_options_are_applied_from_the_first_window(window, context, qtbot, qapp) -> None:
    window.set_theme(ThemeName.DARK)
    window.set_vision(text_size=TextSize.LARGE, warm=True)
    window.close()
    context.settings = load_settings(context.paths, env_files=(), environ={})
    apply_saved_look(qapp, context.paths.config_file)
    again = MainWindow(context)
    qtbot.addWidget(again)
    assert active_vision() == Vision(TextSize.LARGE, warm=True)
    assert again.text_actions[TextSize.LARGE].isChecked() and again.warm_action.isChecked()

    context.paths.config_file.write_text('[ui]\ntext_size = "enorme"\n', encoding="utf-8")
    apply_saved_look(qapp, context.paths.config_file)
    assert (active_theme(), active_vision()) == (ThemeName.SYSTEM, Vision())
