"""Visual themes: the native look in light or dark, and a neon console one.

Widgets ask here for the colors that carry a meaning, so none of them keeps its own.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from enum import Enum, StrEnum, auto

from PySide6.QtCore import QEvent, Qt
from PySide6.QtGui import QColor, QFont, QGuiApplication, QPalette
from PySide6.QtWidgets import QApplication, QComboBox, QLabel, QWidget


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
    chart=ChartColors("#191919", "#666666", "#dcdcdc", "#257de0", "#f47230", "#00b894"),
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
MATRIX_SURFACE = "#050a07"
MATRIX_TEXT = "#4dff91"
MATRIX_CYAN = "#00e5ff"
MATRIX_MAGENTA = "#ff4fe0"
MATRIX_ROLES: Mapping[QPalette.ColorRole, str] = {
    QPalette.ColorRole.Window: MATRIX_SURFACE,
    QPalette.ColorRole.WindowText: MATRIX_TEXT,
    QPalette.ColorRole.Base: "#08110c",
    QPalette.ColorRole.AlternateBase: "#0d1a12",
    QPalette.ColorRole.Text: MATRIX_TEXT,
    QPalette.ColorRole.PlaceholderText: "#5fa67d",
    QPalette.ColorRole.Button: "#0b1610",
    QPalette.ColorRole.ButtonText: MATRIX_TEXT,
    QPalette.ColorRole.BrightText: MATRIX_MAGENTA,
    QPalette.ColorRole.Highlight: "#0b4552",
    QPalette.ColorRole.HighlightedText: "#d8fbff",
    QPalette.ColorRole.Accent: MATRIX_CYAN,
    QPalette.ColorRole.Link: MATRIX_CYAN,
    QPalette.ColorRole.LinkVisited: MATRIX_MAGENTA,
    QPalette.ColorRole.ToolTipBase: "#0b1610",
    QPalette.ColorRole.ToolTipText: MATRIX_TEXT,
    QPalette.ColorRole.Light: "#1f8f5a",
    QPalette.ColorRole.Midlight: "#176b43",
    QPalette.ColorRole.Mid: "#14593a",
    QPalette.ColorRole.Dark: "#0f3a26",
    QPalette.ColorRole.Shadow: "#000000",
}
MATRIX_DISABLED = "#3f7a57"
# Text colors stay in the palette: a color for every widget here would hide the tones.
# The font goes here because Qt drops a new application font when a style sheet follows it.
MATRIX_STYLE = f"""
QWidget {{ font-family: {", ".join(f'"{name}"' for name in MATRIX_FONTS)}, monospace; }}
QPushButton {{
    background: #0b1610; border: 1px solid #1f8f5a; border-radius: 3px; padding: 5px 8px;
}}
QPushButton:hover {{ background: #062027; border-color: {MATRIX_CYAN}; color: {MATRIX_CYAN}; }}
QPushButton:pressed {{ background: #3a0a35; border-color: {MATRIX_MAGENTA}; }}
QPushButton:focus, QPushButton:default {{ border-color: {MATRIX_MAGENTA}; }}
QPushButton:disabled {{ border-color: #17382a; color: {MATRIX_DISABLED}; }}
QLineEdit, QPlainTextEdit, QTextBrowser {{
    background: #08110c; border: 1px solid #1f8f5a; border-radius: 3px; padding: 4px;
}}
QLineEdit:focus, QPlainTextEdit:focus {{ border-color: {MATRIX_CYAN}; }}
QLineEdit:disabled {{ border-color: #17382a; }}
QAbstractSpinBox QLineEdit {{ border: none; padding: 0; }}
QComboBox, QDateEdit {{
    background: #0b1610; border: 1px solid #1f8f5a; border-radius: 3px; padding: 4px 5px;
}}
QComboBox:hover, QComboBox:focus, QDateEdit:focus {{ border-color: {MATRIX_CYAN}; }}
QComboBox:disabled, QDateEdit:disabled {{ border-color: #17382a; }}
QCheckBox::indicator, QAbstractItemView::indicator {{
    width: 11px; height: 11px; background: #08110c; border: 1px solid #2fae72; border-radius: 2px;
}}
QCheckBox::indicator:hover, QCheckBox::indicator:focus {{ border-color: {MATRIX_CYAN}; }}
QCheckBox::indicator:checked, QAbstractItemView::indicator:checked {{
    background: {MATRIX_CYAN}; border-color: {MATRIX_CYAN};
}}
QTableView, QListWidget {{ border: 1px solid #14593a; }}
QTableView::item {{ padding: 0 4px; }}
QCalendarWidget {{ min-width: 330px; min-height: 230px; }}
QCalendarWidget QTableView::item {{ padding: 0; }}
QToolButton#qt_calendar_prevmonth {{ qproperty-arrowType: LeftArrow; }}
QToolButton#qt_calendar_nextmonth {{ qproperty-arrowType: RightArrow; }}
QHeaderView::section {{
    background: #0d1a12; color: {MATRIX_CYAN}; border: none;
    border-bottom: 1px solid {MATRIX_MAGENTA}; padding: 6px;
}}
QListWidget#navigation {{ border: none; border-right: 1px solid #14593a; }}
QListWidget#navigation::item {{ padding: 7px 6px; border-left: 3px solid transparent; }}
QListWidget#navigation::item:selected {{
    background: #0b2c33; color: {MATRIX_CYAN}; border-left-color: {MATRIX_MAGENTA};
}}
QLabel#heading {{ color: {MATRIX_CYAN}; }}
StatTile {{ background: #08110c; border: 1px solid #0f7f8f; border-radius: 3px; }}
QMenuBar::item:selected, QMenu::item:selected {{ background: #0b4552; color: #d8fbff; }}
QMenu {{ border: 1px solid #1f8f5a; }}
QTabWidget::pane {{ border: 1px solid #14593a; }}
QTabBar::tab {{
    background: #08110c; border: 1px solid #14593a; border-bottom: none; padding: 6px 12px;
}}
QTabBar::tab:selected {{ color: {MATRIX_CYAN}; border-top: 2px solid {MATRIX_MAGENTA}; }}
QToolTip {{ background: #0b1610; color: {MATRIX_TEXT}; border: 1px solid {MATRIX_CYAN}; }}
"""

_active = ThemeName.SYSTEM
_native_style = ""


def active_theme() -> ThemeName:
    return _active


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
    global _active, _native_style
    _native_style = _native_style or app.style().name()
    if name is _active:
        return
    _active = name
    schemes = {
        ThemeName.SYSTEM: Qt.ColorScheme.Unknown,
        ThemeName.LIGHT: Qt.ColorScheme.Light,
    }
    # The dark scheme also gives the console theme a dark title bar.
    app.styleHints().setColorScheme(schemes.get(name, Qt.ColorScheme.Dark))
    app.setStyleSheet("")
    if name is ThemeName.MATRIX:
        app.setStyle("Fusion")
        app.setPalette(_matrix_palette())
        app.setStyleSheet(MATRIX_STYLE)
    else:
        app.setStyle(_native_style)
        app.setPalette(QPalette())  # An empty palette gives the control back to the style.
        # A list already opened keeps the colors of the console theme by itself.
        for combo in [w for w in app.allWidgets() if isinstance(w, QComboBox)]:
            combo.view().setPalette(QPalette())


def _matrix_palette() -> QPalette:
    palette = QPalette()
    for role, color in MATRIX_ROLES.items():
        palette.setColor(role, QColor(color))
    for role in (
        QPalette.ColorRole.WindowText,
        QPalette.ColorRole.Text,
        QPalette.ColorRole.ButtonText,
    ):
        palette.setColor(QPalette.ColorGroup.Disabled, role, QColor(MATRIX_DISABLED))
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
