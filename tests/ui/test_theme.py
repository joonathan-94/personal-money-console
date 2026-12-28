from __future__ import annotations

from datetime import date

import pytest
from PySide6.QtCore import QSize
from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import QApplication, QComboBox, QLabel

from money_console.config.settings import load_settings
from money_console.presentation.dashboard_page import DashboardPage
from money_console.presentation.goals_page import GoalsPage
from money_console.presentation.main_window import MainWindow
from money_console.presentation.matrix_effects import wave_hue
from money_console.presentation.month_shadows import MonthShadows, month_stage
from money_console.presentation.palettes import LOOKS, ThemeName, Tone
from money_console.presentation.settings_dialog import SettingsDialog
from money_console.presentation.theme import (
    MATRIX_FONTS,
    ToneLabel,
    active_theme,
    apply_theme,
    tone_color,
)

pytestmark = pytest.mark.ui

ROLE = QPalette.ColorRole


def test_console_has_no_pink() -> None:
    look = LOOKS[ThemeName.MATRIX]
    hues = [QColor(color).hue() for color in (look.accent_alt, look.chart.expense)]
    hues += [360 * wave_hue(step / 50) for step in range(50)]
    assert all(120 <= hue <= 275 for hue in hues), "From green to violet."
    assert wave_hue(0) == pytest.approx(wave_hue(1)), "The ends of the line meet."


@pytest.mark.parametrize(
    ("day", "stage"),
    [
        (date(2026, 12, 1), 0),
        (date(2026, 12, 11), 0),
        (date(2026, 12, 12), 1),
        (date(2026, 12, 31), 2),
        (date(2027, 2, 10), 0),
        (date(2027, 2, 28), 2),
    ],
)
def test_each_third_of_the_month_has_its_shadow(day, stage) -> None:
    assert month_stage(day) == stage


def test_shadows_belong_to_the_console_theme(window) -> None:
    home, later = window.page(DashboardPage), GoalsPage
    shadows = home.findChild(MonthShadows)
    assert shadows.isHidden()
    window.set_theme(ThemeName.MATRIX)
    assert shadows.isVisible()
    assert f"Día {date.today().day} de" in shadows.toolTip()
    window.open_section(later.title)
    assert window.page(later).findChild(MonthShadows).isVisible()
    window.set_theme(ThemeName.DARK)
    assert shadows.isHidden() and window.page(later).findChild(MonthShadows).isHidden()


def test_theme_follows_the_system_until_it_is_changed(window, context) -> None:
    assert active_theme() is ThemeName.SYSTEM
    assert window.theme_button.text() == "Tema: Automático"
    assert window.rgb_line.isHidden()
    assert window.stack.currentWidget().findChild(QLabel, "heading").text() == "Inicio"

    window.theme_actions[ThemeName.MATRIX].trigger()
    assert window.theme_button.text() == "Tema: Matrix RGB"
    assert window.rgb_line.isVisible()
    assert window.stack.currentWidget().findChild(QLabel, "heading").text() == "> Inicio_"
    assert load_settings(context.paths, env_files=(), environ={}).ui.theme == "matrix"


def test_no_color_of_another_theme_is_left_after_changing(window, qtbot) -> None:
    app = QApplication.instance()
    window.set_theme(ThemeName.MATRIX)
    assert window.theme_button.font().family() in MATRIX_FONTS
    window.set_theme(ThemeName.LIGHT)
    assert window.theme_button.font().family() not in MATRIX_FONTS
    window.navigation.setCurrentRow(1)
    for combo in window.findChildren(QComboBox):
        combo.view()  # The lists exist before the other themes paint them.
    names = (ThemeName.MATRIX, ThemeName.DARK, ThemeName.LIGHT, ThemeName.MATRIX, ThemeName.LIGHT)
    for name in names:
        window.set_theme(name)
        qtbot.wait(20)
        own = LOOKS[name]
        foreign = {
            color
            for other, look in LOOKS.items()
            if other is not name
            for color in (look.text, look.window, look.field)
        } - {own.text, own.window, own.field}
        for widget in app.allWidgets():
            if isinstance(widget, ToneLabel):
                continue
            for role in (ROLE.Text, ROLE.Window, ROLE.Base):
                color = widget.palette().color(role).name()
                assert color not in foreign, (name, type(widget).__name__, role, color)


def test_shortcut_goes_through_every_theme(window) -> None:
    seen = []
    for _ in ThemeName:
        window._next_theme()
        seen.append(active_theme())
    assert seen == [ThemeName.LIGHT, ThemeName.DARK, ThemeName.MATRIX, ThemeName.SYSTEM]


def test_tones_follow_the_theme(qtbot) -> None:
    label = ToneLabel(Tone.NEGATIVE, "Error")
    qtbot.addWidget(label)
    app = QApplication.instance()
    seen = set()
    for name in (ThemeName.LIGHT, ThemeName.DARK, ThemeName.MATRIX, ThemeName.LIGHT):
        apply_theme(app, name)
        QApplication.processEvents()
        color = label.palette().color(ROLE.WindowText)
        assert color == tone_color(Tone.NEGATIVE)
        seen.add(color.name())
    assert len(seen) == 3  # The dark theme is our own, so it works without a desktop too.
    label.set_tone(None)
    assert label.palette().color(ROLE.WindowText) == app.palette().color(ROLE.WindowText)


def test_animations_only_run_when_they_can_be_seen(window, context, qtbot, settle) -> None:
    shadows = window.stack.currentWidget().findChild(MonthShadows)
    animations = [window.rain.animation, window.rgb_line.animation, shadows.animation]

    def wait_running(expected: bool) -> None:
        qtbot.waitUntil(lambda: all(a.is_running is expected for a in animations), timeout=2000)

    wait_running(False)
    window.set_theme(ThemeName.MATRIX)
    wait_running(True)
    window.hide()
    wait_running(False)
    window.show()
    wait_running(True)
    window.showMinimized()
    wait_running(False)
    window.showNormal()
    wait_running(True)

    window.open_settings()
    settle()
    dialog = window.findChild(SettingsDialog)
    dialog.animations_check.setChecked(False)
    dialog.submit()
    settle()
    wait_running(False)
    assert not load_settings(context.paths, env_files=(), environ={}).ui.animations

    window.set_theme(ThemeName.LIGHT)
    assert not any(a.is_running for a in animations)


def test_window_size_is_remembered(window, context, qtbot) -> None:
    window.resize(QSize(1180, 640))
    window.close()
    context.settings = load_settings(context.paths, env_files=(), environ={})
    again = MainWindow(context)
    qtbot.addWidget(again)
    # Only the height: the simulated screen of the CI is narrower than the window.
    assert again.height() == 640

    context.settings.ui.window_geometry = "dañado"
    damaged = MainWindow(context)
    qtbot.addWidget(damaged)
    assert damaged.size() == QSize(1100, 700)


def test_failing_to_save_the_theme_does_not_block_it(window, context) -> None:
    context.paths.config_file.unlink()
    context.paths.config_file.mkdir()
    window.set_theme(ThemeName.DARK)
    assert active_theme() is ThemeName.DARK
    assert "No se pudo guardar" in window.toast.text
