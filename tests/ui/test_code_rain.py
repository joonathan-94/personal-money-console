from __future__ import annotations

from datetime import date

import pytest
from PySide6.QtCore import QSize
from PySide6.QtWidgets import QWidget

from money_console.presentation import code_rain
from money_console.presentation.code_rain import CodeRain, phrases, rain_hue
from money_console.presentation.palettes import ThemeName, Tone
from money_console.presentation.theme import apply_theme

pytestmark = pytest.mark.ui


@pytest.fixture
def rain(qtbot, qapp):
    apply_theme(qapp, ThemeName.MATRIX)
    parent = QWidget()
    qtbot.addWidget(parent)
    parent.resize(190, 140)
    panel = CodeRain(parent)
    panel.setGeometry(parent.rect())
    parent.show()
    yield panel  # Its window must outlive the test.


def _frames(panel: CodeRain, seconds: float) -> None:
    """Let time go by without waiting for it."""
    for _ in range(round(seconds / 0.1)):
        panel._clock.start()
        panel._clock = _FixedClock()
        panel._advance()


class _FixedClock:
    def isValid(self) -> bool:  # noqa: N802
        return True

    def start(self) -> None: ...

    def restart(self) -> int:
        return 100


def test_the_rain_writes_the_date_and_erases_it(rain) -> None:
    _frames(rain, 1)
    phrase = rain._phrase
    assert phrase.text == phrases(date.today())[0]
    assert phrase.presence == 0
    _frames(rain, code_rain.HOLD)
    assert phrase.presence == 1
    assert all(phrase.letter(n) == (True, 1.0) for n in range(len(phrase.text)))
    _frames(rain, code_rain.REST - code_rain.HOLD)
    assert rain._phrase.text == phrases(date.today())[1], "Another one follows."


def test_phrases_fit_in_the_panel_and_are_true() -> None:
    assert phrases(date(2027, 2, 9)) == ("9 FEB 2027", "DÍA 9 DE 28", "KAKEIBO")
    width = 190 - 1 - 2 * code_rain.MARGIN
    for month in range(1, 13):
        for text in phrases(date(2026, month, 28)):
            assert len(text) * code_rain.LETTER.width() <= width


def test_every_frame_draws_something_new(rain) -> None:
    _frames(rain, 3)
    first = rain.grab().toImage()
    _frames(rain, 1)
    assert rain.grab().toImage() != first
    rain.surge()
    _frames(rain, 0.5)
    assert 0 < rain._surge < 1
    _frames(rain, 1)
    assert rain._surge == 0


def test_it_gives_way_when_there_is_no_room_or_another_theme(rain, qapp) -> None:
    assert not rain.panel().isEmpty()
    rain.resize(190, code_rain.MIN_HEIGHT)
    assert rain.panel().isEmpty()
    _frames(rain, 0.2)  # Nothing to do, and nothing fails.
    rain.grab()
    rain.resize(190, 400)
    _frames(rain, 0.2)
    assert rain._drawn_for[0] == rain.panel().size()
    apply_theme(qapp, ThemeName.LIGHT)
    assert rain.panel().isEmpty()


def test_its_colors_go_from_green_to_violet_and_never_pink() -> None:
    hues = [360 * rain_hue(step / 100) for step in range(100)]
    assert min(hues) >= 130 and max(hues) <= 265
    assert sum(hue < 200 for hue in hues) > 50, "Mostly green."


def test_the_menu_leaves_the_free_space_to_the_rain(window, qtbot) -> None:
    window.resize(QSize(1100, 900))
    window.set_theme(ThemeName.MATRIX)
    qtbot.waitUntil(lambda: window.rain.panel().height() > 200, timeout=2000)
    last = window.navigation.item(window.navigation.count() - 1)
    # Only the height matters: the width of a name depends on the fonts of each computer.
    lowest = window.navigation.visualItemRect(last).bottom()
    assert lowest <= window.navigation.viewport().rect().bottom()
    window._notify("No se pudo", Tone.WARNING)
    assert window.rain._surge == 0
    window._notify("Guardado")
    assert window.rain._surge == 1
