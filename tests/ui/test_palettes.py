"""Audit of the colors: every combination a person can choose must be comfortable to read."""

from __future__ import annotations

import itertools

import pytest
from PySide6.QtGui import QColor

from money_console.presentation.palettes import (
    LOOKS,
    READABLE,
    STRONG_TEXT,
    VERY_READABLE,
    VISIBLE,
    Look,
    ThemeName,
    Tone,
    Vision,
    adapted_look,
    contrast,
)

pytestmark = pytest.mark.ui

VISIONS = {
    "normal": Vision(),
    "warm": Vision(warm=True),
    "contrast": Vision(high_contrast=True),
    "warm and contrast": Vision(warm=True, high_contrast=True),
}
EVERY_LOOK = [
    pytest.param(theme, vision, id=f"{theme.value}, {name}")
    for theme in LOOKS
    for name, vision in VISIONS.items()
]
# How each kind of color blindness mixes the red, green and blue light (Machado, 2009).
COLOR_BLINDNESS = {
    "protan": (
        (0.152286, 1.052583, -0.204868),
        (0.114503, 0.786281, 0.099216),
        (-0.003882, -0.048116, 1.051998),
    ),
    "deutan": (
        (0.367322, 0.860646, -0.227968),
        (0.280085, 0.672501, 0.047413),
        (-0.011820, 0.042940, 0.968881),
    ),
    "tritan": (
        (1.255528, -0.076749, -0.178779),
        (-0.078411, 0.930809, 0.147602),
        (0.004733, 0.691367, 0.303900),
    ),
}
FILTERED = (1.0, 0.92, 0.45)  # What glasses that filter blue light let through.


def _light(color: str) -> list[float]:
    return [
        c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4
        for c in QColor(color).getRgbF()[:3]
    ]


def _blind(light: list[float], kind: str) -> list[float]:
    rows = COLOR_BLINDNESS[kind]
    return [min(max(sum(a * b for a, b in zip(row, light, strict=True)), 0), 1) for row in rows]


def _filtered(light: list[float]) -> list[float]:
    return [a * b for a, b in zip(light, FILTERED, strict=True)]


def _distance(first: list[float], second: list[float]) -> float:
    """Return how different two colors look, from 0 to 100 (OKLab)."""

    def lab(light: list[float]) -> tuple[float, float, float]:
        r, g, b = light
        long = (0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b) ** (1 / 3)
        medium = (0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b) ** (1 / 3)
        short = (0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b) ** (1 / 3)
        return (
            0.2104542553 * long + 0.7936177850 * medium - 0.0040720468 * short,
            1.9779984951 * long - 2.4285922050 * medium + 0.4505937099 * short,
            0.0259040371 * long + 0.7827717662 * medium - 0.8086757660 * short,
        )

    pairs = zip(lab(first), lab(second), strict=True)
    return 100 * sum((a - b) ** 2 for a, b in pairs) ** 0.5


def _closest(colors: list[str], see: object) -> float:
    seen = [see(_light(color)) for color in colors]
    return min(_distance(a, b) for a, b in itertools.combinations(seen, 2))


def _tones(look: Look) -> list[str]:
    return [look.tones[tone] for tone in (Tone.NEGATIVE, Tone.POSITIVE, Tone.WARNING)]


@pytest.mark.parametrize(("theme", "vision"), EVERY_LOOK)
def test_texts_and_edges_can_be_seen(theme, vision) -> None:
    look = adapted_look(theme, vision)
    strong = vision.high_contrast
    needed = VERY_READABLE if strong else READABLE
    texts = [look.placeholder, look.heading, look.accent, look.chart.muted, *look.tones.values()]
    for surface in look.surfaces:
        assert contrast(look.text, surface) >= (STRONG_TEXT if strong else VERY_READABLE)
        assert contrast(look.chart.ink, surface) >= needed
        for text in texts:
            assert contrast(text, surface) >= needed, (text, surface)
        for edge in (look.outline, look.faint):
            assert contrast(edge, surface) >= VISIBLE, (edge, surface)
    assert contrast(look.selected_text, look.selected) >= needed
    for filled in (look.accent, look.heading, look.danger):  # Buttons with a background.
        assert contrast(look.window, filled) >= READABLE, filled
    for mark in (look.chart.income, look.chart.expense, look.chart.goal):
        assert contrast(mark, look.surface) >= VISIBLE, mark


@pytest.mark.parametrize("theme", LOOKS)
def test_colors_with_a_meaning_stay_apart(theme) -> None:
    """For any eyes, also behind glasses that filter blue light."""
    look = LOOKS[theme]
    marks = [look.chart.income, look.chart.expense, look.chart.goal]
    for colors, needed in ((_tones(look), 8), (marks, 12)):
        assert _closest(colors, lambda light: light) >= needed
        assert _closest(colors, _filtered) >= needed
        for kind in COLOR_BLINDNESS:
            assert _closest(colors, lambda light, k=kind: _blind(light, k)) >= needed - 0.1, kind
            both = _closest(colors, lambda light, k=kind: _blind(_filtered(light), k))
            assert both >= needed / 2, kind


@pytest.mark.parametrize("theme", LOOKS)
def test_warm_tones_take_away_blue_light(theme) -> None:
    look, warm = LOOKS[theme], adapted_look(theme, Vision(warm=True))
    for before, after in zip(look.surfaces, warm.surfaces, strict=True):
        assert _light(after)[2] < 0.8 * _light(before)[2]
        assert _light(after)[0] == pytest.approx(_light(before)[0], abs=0.01)


def test_the_background_never_dazzles() -> None:
    for look in LOOKS.values():
        assert not {"#ffffff", "#000000"} & {*look.surfaces, look.text}
    dark = LOOKS[ThemeName.DARK]
    assert max(_light(surface)[2] for surface in dark.surfaces) < 0.04
