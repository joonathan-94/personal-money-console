from __future__ import annotations

from datetime import date

import pytest
from PySide6.QtCore import QSize, Qt
from PySide6.QtWidgets import QWidget

from money_console.presentation import code_rain, rain_guests
from money_console.presentation.code_rain import CodeRain, phrases, rain_hue
from money_console.presentation.maneki_neko import WAVE, WAVE_EVERY, beckon
from money_console.presentation.motion import motion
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


def test_after_the_phrases_a_ball_catches_something(rain) -> None:
    seen = []
    for _ in range(600):
        _frames(rain, 0.1)
        if rain._phrase.text not in seen[-1:]:
            seen.append(rain._phrase.text)
        if not rain._phrase.text:
            break
    assert seen == [*phrases(date.today()), ""], "The ball comes after the three phrases."
    for clock in (code_rain.WRITE + code_rain.APPEARS, code_rain.WOBBLES + 0.2, code_rain.CLICK):
        rain._phrase.clock = clock + 0.1
        rain.grab()  # It can be painted in every moment of its scene.
    _frames(rain, code_rain.REST)
    assert rain._phrase.text == phrases(date.today())[0], "And it starts over."


def test_the_caught_ball_arrives_wobbles_and_leaves() -> None:
    assert code_rain.caught_pose(code_rain.WRITE)[0] == 0
    assert code_rain.caught_pose(code_rain.REST)[0] == 0
    light, size, _ = code_rain.caught_pose(code_rain.HOLD - 0.01)
    assert (light, size) == (1, 1)
    turns = [code_rain.caught_pose(code_rain.WOBBLES + n * 0.05)[2] for n in range(80)]
    assert min(turns) < -15 and max(turns) > 15
    assert code_rain.caught_pose(code_rain.CLICK)[2] == 0, "Still when it closes."


def test_one_small_ball_falls_now_and_then(rain) -> None:
    _frames(rain, rain_guests.BALL_WAIT[0] - 0.5)
    assert rain.guests.ball is None
    _frames(rain, 1)
    ball = rain.guests.ball
    start = ball.y
    _frames(rain, 0.5)
    assert rain.guests.ball is ball and ball.y > start
    rain.grab()
    for _ in range(100):
        _frames(rain, 0.1)
        if rain.guests.ball is None:
            break
    assert rain.guests.ball is None, "It leaves and the next one waits."


def test_visitors_take_turns(rain) -> None:
    _frames(rain, 1)
    assert rain.guests.visit is None
    seen = []
    for _ in range(1500):
        _frames(rain, 0.1)
        if rain.guests.visit is not None:
            rain.grab()  # Each one can be painted during its whole visit.
            kind = rain_guests.VISITORS[rain.guests.visits % len(rain_guests.VISITORS)]
            if kind not in seen:
                seen.append(kind)
        if rain.guests.visits == len(rain_guests.VISITORS):
            break
    assert seen == list(rain_guests.VISITORS)


def test_a_click_calls_a_visitor_and_the_date_makes_room(rain, qtbot) -> None:
    _frames(rain, 1)
    qtbot.mouseClick(rain, Qt.MouseButton.LeftButton)
    assert rain.guests.visit == 0
    _frames(rain, 1)
    assert rain.guests.presence == 1
    qtbot.mouseClick(rain, Qt.MouseButton.LeftButton)
    assert rain.guests.visit > 0, "One at a time."


@pytest.mark.parametrize("theme", [ThemeName.LIGHT, ThemeName.DARK])
def test_the_lucky_cat_keeps_the_place_in_the_other_themes(rain, qapp, qtbot, theme) -> None:
    apply_theme(qapp, theme)
    cat = rain.lucky
    assert cat.geometry() == rain.rect()
    motion().enabled = True
    try:
        cat.animation.sync()
        rain.animation.sync()
        assert cat.animation.is_running and not rain.animation.is_running
        qtbot.mouseClick(cat, Qt.MouseButton.LeftButton)
        for _ in range(40):
            cat._advance()
            cat.grab()  # It can be painted while it beckons and the coin flies.
        assert cat._coin is None
        apply_theme(qapp, ThemeName.MATRIX)
        cat.animation.sync()
        rain.animation.sync()
        assert not cat.animation.is_running
    finally:
        motion().enabled = False


def test_the_lucky_cat_beckons_now_and_then() -> None:
    assert beckon(0.4) > 0.9
    assert beckon(WAVE + 0.1) == 0
    assert beckon(WAVE_EVERY + 0.4) == pytest.approx(beckon(0.4))
