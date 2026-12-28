"""Visual themes: a light one, a dark one and a neon console one.

Widgets ask here for the colors that carry a meaning, so none of them keeps its own.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from enum import Enum, StrEnum, auto
from pathlib import Path

from PySide6.QtCore import QEvent, QPointF, Qt, QTemporaryDir
from PySide6.QtGui import QColor, QFont, QGuiApplication, QImage, QPainter, QPalette, QPen
from PySide6.QtWidgets import (
    QApplication,
    QCalendarWidget,
    QComboBox,
    QLabel,
    QWidget,
)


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
class ThemeColors:
    """Colors checked for contrast and color blindness on the surfaces of the theme."""

    tones: Mapping[Tone, str]
    chart: ChartColors


LIGHT_COLORS = ThemeColors(
    tones={
        Tone.NEGATIVE: "#c4292f",
        Tone.POSITIVE: "#1d7642",
        Tone.WARNING: "#9a5200",
        Tone.MUTED: "#686663",
    },
    chart=ChartColors("#191919", "#666666", "#dcdcdc", "#1f73d6", "#de5f1c", "#00b894"),
)
DARK_COLORS = ThemeColors(
    tones={
        Tone.NEGATIVE: "#ff7b80",
        Tone.POSITIVE: "#4cc38a",
        Tone.WARNING: "#f0a040",
        Tone.MUTED: "#a5a3a0",
    },
    chart=ChartColors("#efefef", "#a8a8a8", "#404040", "#338ced", "#e76624", "#00a888"),
)
MATRIX_COLORS = ThemeColors(
    tones={
        Tone.NEGATIVE: "#ff5f9e",
        Tone.POSITIVE: "#00e5ff",
        Tone.WARNING: "#ffd54a",
        Tone.MUTED: "#5fa67d",
    },
    chart=ChartColors("#4dff91", "#5fa67d", "#14402a", "#00b35c", "#f03fd0", "#00a5bd"),
)

MATRIX_FONTS = ("Cascadia Mono", "Consolas", "Courier New")


@dataclass(frozen=True, slots=True)
class Look:
    """Colors and shape of one theme. All themes share one style sheet built from these."""

    window: str
    surface: str  # Cards, buttons and headers.
    field: str  # Inputs and tables.
    alternate: str
    border: str
    text: str
    faint: str  # Disabled text.
    placeholder: str
    accent: str
    accent_alt: str
    hover: str
    selected: str
    selected_text: str
    heading: str
    radius: int


_ARROWS = QTemporaryDir()  # Removed when the application ends.

LOOKS: Mapping[ThemeName, Look] = {
    # Warm paper with a calm green.
    ThemeName.LIGHT: Look(
        window="#f6f4ef",
        surface="#ffffff",
        field="#ffffff",
        alternate="#f4f2ec",
        border="#ddd7ca",
        text="#22252a",
        faint="#8a867d",
        placeholder="#6d6a63",
        accent="#246b63",
        accent_alt="#c4773b",
        hover="#eeeae0",
        selected="#d8ebe7",
        selected_text="#10352f",
        heading="#1d5650",
        radius=10,
    ),
    # Deep blue night with soft violet.
    ThemeName.DARK: Look(
        window="#12151d",
        surface="#1a1f2b",
        field="#181d28",
        alternate="#1f2533",
        border="#2c3347",
        text="#e8eaf4",
        faint="#767e96",
        placeholder="#959db8",
        accent="#8aa4ff",
        accent_alt="#c792ea",
        hover="#232a3b",
        selected="#2d3862",
        selected_text="#f2f4ff",
        heading="#b9c6ff",
        radius=10,
    ),
    # Neon console: square corners, cyan and magenta.
    ThemeName.MATRIX: Look(
        window="#050a07",
        surface="#0b1610",
        field="#08110c",
        alternate="#0d1a12",
        border="#1f8f5a",
        text="#4dff91",
        faint="#3f7a57",
        placeholder="#5fa67d",
        accent="#00e5ff",
        accent_alt="#ff4fe0",
        hover="#062027",
        selected="#0b4552",
        selected_text="#d8fbff",
        heading="#00e5ff",
        radius=3,
    ),
}


def palette_roles(look: Look) -> Mapping[QPalette.ColorRole, str]:
    role = QPalette.ColorRole
    return {
        role.Window: look.window,
        role.WindowText: look.text,
        role.Base: look.field,
        role.AlternateBase: look.alternate,
        role.Text: look.text,
        role.PlaceholderText: look.placeholder,
        role.Button: look.surface,
        role.ButtonText: look.text,
        role.BrightText: look.accent_alt,
        role.Highlight: look.selected,
        role.HighlightedText: look.selected_text,
        role.Accent: look.accent,
        role.Link: look.accent,
        role.LinkVisited: look.accent_alt,
        role.ToolTipBase: look.surface,
        role.ToolTipText: look.text,
        role.Light: look.hover,
        role.Midlight: look.alternate,
        role.Mid: look.border,
        role.Dark: look.border,
        role.Shadow: "#000000",
    }


def _arrow(color: str) -> str:
    """Return a picture of a drop down arrow; a style sheet can only read it from a file."""
    path = Path(_ARROWS.path()) / f"arrow-{color.lstrip('#')}.png"
    if not path.exists():
        image = QImage(20, 20, QImage.Format.Format_ARGB32_Premultiplied)
        image.fill(Qt.GlobalColor.transparent)
        painter = QPainter(image)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        pen = QPen(QColor(color), 2.4)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        painter.setPen(pen)
        painter.drawPolyline([QPointF(4, 7), QPointF(10, 13), QPointF(16, 7)])
        painter.end()
        image.save(str(path))
    return path.as_posix()


def style_sheet(look: Look) -> str:
    """Text colors stay in the palette: a color for every widget would hide the tones."""
    r = look.radius
    return f"""
QPushButton {{
    background: {look.surface}; border: 1px solid {look.border}; border-radius: {r}px;
    padding: 6px 12px;
}}
QPushButton:hover {{ background: {look.hover}; border-color: {look.accent}; }}
QPushButton:pressed {{ background: {look.selected}; border-color: {look.accent_alt}; }}
QPushButton:focus, QPushButton:default {{ border-color: {look.accent}; }}
QPushButton[primary="true"] {{
    background: {look.accent}; color: {look.window}; border-color: {look.accent};
    font-weight: 600;
}}
QPushButton[primary="true"]:hover {{
    background: {look.heading}; color: {look.window}; border-color: {look.heading};
}}
QPushButton[primary="true"]:focus {{ border-color: {look.accent_alt}; }}
QPushButton:disabled, QPushButton[primary="true"]:disabled {{
    background: {look.surface}; color: {look.faint}; border-color: {look.alternate};
}}
QLineEdit, QPlainTextEdit, QTextBrowser, QComboBox, QDateEdit {{
    background: {look.field}; border: 1px solid {look.border}; border-radius: {r}px;
    padding: 4px 6px;
}}
QLineEdit:focus, QPlainTextEdit:focus, QComboBox:focus, QDateEdit:focus, QComboBox:hover {{
    border-color: {look.accent};
}}
QLineEdit:disabled, QComboBox:disabled, QDateEdit:disabled {{
    color: {look.faint}; border-color: {look.alternate};
}}
QAbstractSpinBox QLineEdit {{ border: none; padding: 0; }}
QComboBox::drop-down, QDateEdit::drop-down {{
    border: none; background: transparent; width: 20px;
}}
QComboBox::down-arrow, QDateEdit::down-arrow {{
    image: url("{_arrow(look.text)}"); width: 10px; height: 10px;
}}
QComboBox::down-arrow:disabled, QDateEdit::down-arrow:disabled {{
    image: url("{_arrow(look.faint)}");
}}
QCheckBox::indicator, QAbstractItemView::indicator {{
    width: 11px; height: 11px; background: {look.field}; border: 1px solid {look.faint};
    border-radius: 2px;
}}
QCheckBox::indicator:hover, QCheckBox::indicator:focus {{ border-color: {look.accent}; }}
QCheckBox::indicator:checked, QAbstractItemView::indicator:checked {{
    background: {look.accent}; border-color: {look.accent};
}}
QCheckBox::indicator:disabled {{ border-color: {look.alternate}; }}
QTableView, QListWidget {{
    background: {look.field}; border: 1px solid {look.border}; border-radius: {r}px;
}}
QTableView::item {{ padding: 0 4px; }}
QTableView QHeaderView {{ background: transparent; border: none; }}
QCalendarWidget {{ min-width: 330px; min-height: 230px; }}
QCalendarWidget QTableView::item {{ padding: 0; }}
QToolButton#qt_calendar_prevmonth {{ qproperty-arrowType: LeftArrow; }}
QToolButton#qt_calendar_nextmonth {{ qproperty-arrowType: RightArrow; }}
QHeaderView::section {{
    background: {look.surface}; border: none; border-bottom: 2px solid {look.border};
    padding: 7px 6px; font-weight: 600;
}}
QTableView QHeaderView::section:first, QTableView QHeaderView::section:only-one {{
    border-top-left-radius: {max(r - 1, 0)}px;
}}
QTableView QHeaderView::section:last, QTableView QHeaderView::section:only-one {{
    border-top-right-radius: {max(r - 1, 0)}px;
}}
QWidget#sidebar {{ background: {look.surface}; border-right: 1px solid {look.border}; }}
QListWidget#navigation {{
    background: {look.surface}; border: none; border-radius: 0; outline: 0;
}}
QListWidget#navigation::item {{
    padding: 7px 6px; border-left: 3px solid transparent; border-radius: {r // 2}px;
}}
QListWidget#navigation::item:hover {{ background: {look.hover}; }}
QListWidget#navigation::item:selected {{
    background: {look.selected}; color: {look.selected_text}; border-left-color: {look.accent};
}}
QListWidget#help_index::item {{ padding: 2px 8px; }}
QListWidget#help_index::item:hover {{ background: {look.hover}; }}
QListWidget#help_index::item:selected {{
    background: {look.selected}; color: {look.selected_text};
}}
QLabel#heading {{ color: {look.heading}; }}
QFrame#splash {{
    background: {look.surface}; border: 1px solid {look.accent}; border-radius: {r}px;
}}
QFrame#card {{
    background: {look.surface}; border: 1px solid {look.border}; border-radius: {r}px;
}}
QGroupBox {{
    background: {look.surface}; border: 1px solid {look.border}; border-radius: {r}px;
    margin-top: 1.5em; padding: 6px 4px;
}}
QGroupBox::title {{ subcontrol-origin: margin; subcontrol-position: top left; padding: 0 2px; }}
StatTile {{
    background: {look.surface}; border: 1px solid {look.border};
    border-top: 3px solid {look.accent}; border-radius: {r}px;
}}
QMenuBar::item:selected, QMenu::item:selected {{
    background: {look.selected}; color: {look.selected_text};
}}
QMenu {{ background: {look.surface}; border: 1px solid {look.border}; }}
QMenu::item {{ padding: 5px 24px 5px 16px; }}
QTabWidget::pane {{ border: 1px solid {look.border}; border-radius: {r}px; }}
QTabBar::tab {{
    background: {look.field}; border: 1px solid {look.border}; border-bottom: none;
    padding: 6px 14px;
}}
QTabBar::tab:selected {{ border-top: 2px solid {look.accent}; }}
QToolTip {{
    background: {look.surface}; color: {look.text}; border: 1px solid {look.accent};
}}
QScrollBar:vertical {{ width: 10px; background: transparent; margin: 0; }}
QScrollBar:horizontal {{ height: 10px; background: transparent; margin: 0; }}
QScrollBar::handle {{ background: {look.border}; border-radius: 4px; }}
QScrollBar::handle:vertical {{ min-height: 28px; }}
QScrollBar::handle:horizontal {{ min-width: 28px; }}
QScrollBar::handle:hover {{ background: {look.accent}; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: none; }}
""" + (_console_style(look) if look is LOOKS[ThemeName.MATRIX] else "")


def _console_style(look: Look) -> str:
    # The font goes here because Qt drops a new application font when a style sheet follows it.
    fonts = ", ".join(f'"{name}"' for name in MATRIX_FONTS)
    return f"""
QWidget {{ font-family: {fonts}, monospace; }}
QPushButton:hover {{ color: {look.accent}; }}
QPushButton:focus, QPushButton:default {{ border-color: {look.accent_alt}; }}
QHeaderView::section {{ color: {look.accent}; border-bottom: 1px solid {look.accent_alt}; }}
QListWidget#navigation::item:selected {{
    color: {look.accent}; border-left-color: {look.accent_alt};
}}
QTabBar::tab:selected {{ color: {look.accent}; border-top-color: {look.accent_alt}; }}
StatTile {{ border: 1px solid #0f7f8f; border-top: 2px solid {look.accent_alt}; }}
QCheckBox::indicator, QAbstractItemView::indicator {{ border-color: #2fae72; }}
QCheckBox::indicator:checked, QAbstractItemView::indicator:checked {{
    border-color: {look.accent};
}}
"""


MATRIX_ROLES: Mapping[QPalette.ColorRole, str] = palette_roles(LOOKS[ThemeName.MATRIX])

_active = ThemeName.SYSTEM
_shown: ThemeName | None = None  # The look on screen; "system" resolves to light or dark.
_watching = False


def active_theme() -> ThemeName:
    return _active


def shown_look() -> Look:
    """Return the look on screen, once Automatic is resolved."""
    return LOOKS[_shown or ThemeName.LIGHT]


def is_matrix() -> bool:
    return _active is ThemeName.MATRIX


def colors() -> ThemeColors:
    if is_matrix():
        return MATRIX_COLORS
    window = QGuiApplication.palette().color(QPalette.ColorRole.Window)
    return DARK_COLORS if window.lightness() < 128 else LIGHT_COLORS


def tone_color(tone: Tone) -> QColor:
    return QColor(colors().tones[tone])


def apply_theme(app: QApplication, name: ThemeName) -> None:
    """Change the look of the whole application, including the windows already open."""
    global _active, _watching
    if not _watching:
        _watching = True
        # "Automatic" must follow Windows when it changes between light and dark.
        app.styleHints().colorSchemeChanged.connect(lambda _scheme: _follow_system(app))
    _active = name
    schemes = {
        ThemeName.SYSTEM: Qt.ColorScheme.Unknown,
        ThemeName.LIGHT: Qt.ColorScheme.Light,
    }
    # The dark scheme also gives the console theme a dark title bar.
    app.styleHints().setColorScheme(schemes.get(name, Qt.ColorScheme.Dark))
    _show(app, _resolve(app, name))


def _resolve(app: QApplication, name: ThemeName) -> ThemeName:
    if name is not ThemeName.SYSTEM:
        return name
    dark = app.styleHints().colorScheme() == Qt.ColorScheme.Dark
    return ThemeName.DARK if dark else ThemeName.LIGHT


def _follow_system(app: QApplication) -> None:
    if _active is ThemeName.SYSTEM:
        _show(app, _resolve(app, _active))


def _show(app: QApplication, look_name: ThemeName) -> None:
    global _shown
    if look_name is _shown and app.styleSheet():
        return
    _shown = look_name
    look = LOOKS[look_name]
    app.setStyleSheet("")  # Drop what the previous sheet left on each widget.
    if app.style().name() != "fusion":
        app.setStyle("Fusion")
    app.setPalette(_palette(look))
    app.setStyleSheet(style_sheet(look))
    # A list or calendar already opened would keep the colors of the previous theme.
    for widget in app.allWidgets():
        if isinstance(widget, QComboBox):
            widget.view().setPalette(QPalette())
        elif isinstance(widget, QCalendarWidget):
            widget.setPalette(QPalette())


def _palette(look: Look) -> QPalette:
    palette = QPalette()
    for role, color in palette_roles(look).items():
        palette.setColor(role, QColor(color))
    for role in (
        QPalette.ColorRole.WindowText,
        QPalette.ColorRole.Text,
        QPalette.ColorRole.ButtonText,
    ):
        palette.setColor(QPalette.ColorGroup.Disabled, role, QColor(look.faint))
    return palette


class ToneLabel(QLabel):
    """Label whose text color has a meaning and follows the theme."""

    def __init__(
        self, tone: Tone | None = None, text: str = "", parent: QWidget | None = None
    ) -> None:
        super().__init__(text, parent)
        self._tone = tone
        self.setWordWrap(True)
        self._sync_color()

    def set_tone(self, tone: Tone | None) -> None:
        self._tone = tone
        self._sync_color()

    def changeEvent(self, event: QEvent) -> None:  # noqa: N802
        super().changeEvent(event)
        if event.type() in (QEvent.Type.PaletteChange, QEvent.Type.StyleChange):
            self._sync_color()

    def _sync_color(self) -> None:
        palette = QPalette()
        if self._tone is not None:
            color = tone_color(self._tone)
            if self.palette().color(QPalette.ColorRole.WindowText) == color:
                return  # Setting it again would trigger another palette change without end.
            palette.setColor(QPalette.ColorRole.WindowText, color)
        elif not self.testAttribute(Qt.WidgetAttribute.WA_SetPalette):
            return
        self.setPalette(palette)


class Heading(QLabel):
    """Title of a page, written like a prompt in the console theme."""

    def __init__(self, title: str, parent: QWidget) -> None:
        super().__init__(parent)
        self._title = title
        self.setObjectName("heading")
        self.setAccessibleName(title)
        font = QFont()  # Only the size and the weight are its own; the family is inherited.
        font.setPointSizeF(font.pointSizeF() * 1.6)
        font.setBold(True)
        self.setFont(font)
        self._sync_text()

    def changeEvent(self, event: QEvent) -> None:  # noqa: N802
        super().changeEvent(event)
        if event.type() == QEvent.Type.StyleChange:
            self._sync_text()

    def _sync_text(self) -> None:
        self.setText(f"> {self._title}_" if is_matrix() else self._title)
