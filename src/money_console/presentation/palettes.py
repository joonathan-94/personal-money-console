"""Colors of each theme, and how they adapt to the eyes of each person.

The colors were chosen by measuring them, not only by eye: contrast between texts and
backgrounds, distance between colors with a meaning for color-blind people and behind glasses
that filter blue light. `tests/ui/test_palettes.py` repeats those measures.
"""

from __future__ import annotations

from collections.abc import Callable, Collection, Mapping
from dataclasses import dataclass, replace
from enum import Enum, StrEnum, auto

from PySide6.QtGui import QColor


class ThemeName(StrEnum):
    SYSTEM = "system"
    LIGHT = "light"
    DARK = "dark"
    MATRIX = "matrix"


THEME_LABELS: Mapping[ThemeName, str] = {
    ThemeName.SYSTEM: "Automático",
    ThemeName.LIGHT: "Claro",
    ThemeName.DARK: "Oscuro",
    ThemeName.MATRIX: "Matrix RGB",
}


class TextSize(StrEnum):
    NORMAL = "normal"
    LARGE = "large"
    EXTRA = "extra"


TEXT_SIZE_LABELS: Mapping[TextSize, str] = {
    TextSize.NORMAL: "Normal",
    TextSize.LARGE: "Grande",
    TextSize.EXTRA: "Muy grande",
}
TEXT_SCALES: Mapping[TextSize, float] = {
    TextSize.NORMAL: 1.0,
    TextSize.LARGE: 1.17,
    TextSize.EXTRA: 1.34,
}


@dataclass(frozen=True, slots=True)
class Vision:
    """What a person needs to read comfortably, on top of any theme."""

    text_size: TextSize = TextSize.NORMAL
    high_contrast: bool = False
    warm: bool = False  # Less blue light.


class Tone(Enum):
    """What a color means, whatever the theme."""

    NEGATIVE = auto()
    POSITIVE = auto()
    WARNING = auto()
    MUTED = auto()


@dataclass(frozen=True, slots=True)
class ChartColors:
    ink: str
    muted: str
    grid: str
    income: str
    expense: str
    goal: str


@dataclass(frozen=True, slots=True)
class Look:
    """Colors and shape of one theme. All themes share one style sheet built from these."""

    window: str
    surface: str  # Cards, buttons and headers.
    field: str  # Inputs and tables.
    alternate: str
    border: str  # Only separates areas.
    outline: str  # Tells where a field or a box is, so it must be seen.
    text: str
    faint: str  # Disabled text.
    placeholder: str
    accent: str
    accent_alt: str
    hover: str
    selected: str
    selected_text: str
    heading: str
    tones: Mapping[Tone, str]
    chart: ChartColors
    radius: int
    is_console: bool = False

    @property
    def danger(self) -> str:
        return self.tones[Tone.NEGATIVE]

    @property
    def surfaces(self) -> tuple[str, ...]:
        """Every background a text can be on, except the one of what is selected."""
        return (self.window, self.surface, self.field, self.alternate, self.hover)


LOOKS: Mapping[ThemeName, Look] = {
    # Warm paper with a calm green. Nothing is pure white: it dazzles on a big screen.
    ThemeName.LIGHT: Look(
        window="#f2eee5",
        surface="#fbf9f3",
        field="#fdfbf6",
        alternate="#f5f2ea",
        border="#d9d2c2",
        outline="#8b8270",
        text="#2a2926",
        faint="#857f73",
        placeholder="#625e56",
        accent="#22655c",
        accent_alt="#a65c28",
        hover="#ebe6d9",
        selected="#d0e4de",
        selected_text="#12352f",
        heading="#1c554d",
        tones={
            Tone.NEGATIVE: "#861c26",
            Tone.POSITIVE: "#146a60",
            Tone.WARNING: "#83540c",
            Tone.MUTED: "#5f5b54",
        },
        chart=ChartColors("#2a2926", "#5f5b54", "#ddd7c9", "#3c81ce", "#bf7333", "#10654a"),
        radius=10,
    ),
    # Quiet slate with sage and sand: hardly any blue light, and no pure black behind the texts.
    ThemeName.DARK: Look(
        window="#16181b",
        surface="#1f2226",
        field="#1b1e21",
        alternate="#23272b",
        border="#363b41",
        outline="#757c85",
        text="#e4e1d9",
        faint="#7f858d",
        placeholder="#a8a79f",
        accent="#86c7b8",
        accent_alt="#d8b57e",
        hover="#2a2f34",
        selected="#2d4b46",
        selected_text="#eef7f3",
        heading="#b5dccf",
        tones={
            Tone.NEGATIVE: "#f08572",
            Tone.POSITIVE: "#86dccb",
            Tone.WARNING: "#f0c65a",
            Tone.MUTED: "#a8a79f",
        },
        chart=ChartColors("#e4e1d9", "#a8a79f", "#3a3f45", "#6a93d6", "#d87a14", "#8cdbb2"),
        radius=10,
    ),
    # Console: square corners, a softened green instead of a neon one, cyan and violet.
    ThemeName.MATRIX: Look(
        window="#060b08",
        surface="#0c1711",
        field="#09120d",
        alternate="#0e1b13",
        border="#1c5c3d",
        outline="#2e9563",
        text="#7be8a8",
        faint="#4c8a66",
        placeholder="#6cab88",
        accent="#4fd8e8",
        accent_alt="#b592ff",
        hover="#0a242a",
        selected="#10434d",
        selected_text="#dcf8fb",
        heading="#63dcea",
        tones={
            Tone.NEGATIVE: "#f5705a",
            Tone.POSITIVE: "#3fd8f0",
            Tone.WARNING: "#f2d649",
            Tone.MUTED: "#6cab88",
        },
        chart=ChartColors("#7be8a8", "#6cab88", "#17402b", "#00a857", "#a06ae0", "#72d4e4"),
        radius=3,
        is_console=True,
    ),
}

READABLE = 4.5  # What WCAG 2.2 asks for texts, and here for edges in the high contrast mode.
VERY_READABLE = 7.0
VISIBLE = 3.0  # For what is not a text: the edge of a field, a bar.
STRONG_TEXT = 13.0
WARM = (1.0, 0.94, 0.78)  # How much of the red, green and blue light is left.


def luminance(color: str) -> float:
    channels = [
        c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4
        for c in QColor(color).getRgbF()[:3]
    ]
    return 0.2126 * channels[0] + 0.7152 * channels[1] + 0.0722 * channels[2]


def contrast(first: str, second: str) -> float:
    high, low = sorted((luminance(first), luminance(second)), reverse=True)
    return (high + 0.05) / (low + 0.05)


def _reach(color: str, surfaces: Collection[str], ratio: float) -> str:
    """Move a color away from its backgrounds only as much as the contrast needs."""
    dark_surfaces = luminance(next(iter(surfaces))) < 0.18
    end = 1.0 if dark_surfaces else 0.0
    start = QColor(color).getRgbF()[:3]
    for step in range(21):
        moved = [channel + (end - channel) * step / 20 for channel in start]
        result = QColor.fromRgbF(*moved).name()
        if all(contrast(result, surface) >= ratio for surface in surfaces):
            break
    return result


def _warmed(color: str) -> str:
    channels = QColor(color).getRgbF()[:3]
    return QColor.fromRgbF(*(c * k for c, k in zip(channels, WARM, strict=True))).name()


def adapted_look(name: ThemeName, vision: Vision) -> Look:
    """Return the look of a theme for the eyes of one person."""
    look = LOOKS[name]
    if vision.warm:
        look = _each_color(look, _warmed)
    if vision.warm or vision.high_contrast:
        look = _keep_readable(look, strong=vision.high_contrast)
    return look


def _each_color(look: Look, change: Callable[[str], str]) -> Look:
    colors = {
        field: change(getattr(look, field))
        for field in Look.__slots__
        if field not in ("tones", "chart", "radius", "is_console")
    }
    chart = ChartColors(*(change(getattr(look.chart, field)) for field in ChartColors.__slots__))
    tones = {tone: change(color) for tone, color in look.tones.items()}
    return replace(look, **colors, chart=chart, tones=tones)


def _keep_readable(look: Look, *, strong: bool) -> Look:
    text = VERY_READABLE if strong else READABLE
    edge = READABLE if strong else VISIBLE

    def reach(color: str, ratio: float) -> str:
        return _reach(color, look.surfaces, ratio)

    return replace(
        look,
        text=reach(look.text, STRONG_TEXT if strong else text),
        placeholder=reach(look.placeholder, text),
        faint=reach(look.faint, edge),
        accent=reach(look.accent, text),
        accent_alt=reach(look.accent_alt, READABLE),
        heading=reach(look.heading, text),
        outline=reach(look.outline, edge),
        border=reach(look.border, VISIBLE) if strong else look.border,
        selected_text=_reach(look.selected_text, (look.selected,), text),
        tones={tone: reach(color, text) for tone, color in look.tones.items()},
        chart=replace(
            look.chart,
            ink=reach(look.chart.ink, STRONG_TEXT if strong else text),
            muted=reach(look.chart.muted, text),
            # Going further would make them look alike for a color-blind person.
            income=reach(look.chart.income, VISIBLE),
            expense=reach(look.chart.expense, VISIBLE),
            goal=reach(look.chart.goal, VISIBLE),
        ),
    )
