"""Applies the look of each theme, whose colors are in `palettes`, and the size of the texts.

Widgets ask here for the colors that carry a meaning, so none of them keeps its own.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from pathlib import Path

from PySide6.QtCore import QDate, QEvent, QPointF, QRectF, Qt, QTemporaryDir
from PySide6.QtGui import (
    QColor,
    QFont,
    QImage,
    QPainter,
    QPalette,
    QPen,
    QTextCharFormat,
)
from PySide6.QtWidgets import (
    QApplication,
    QCalendarWidget,
    QComboBox,
    QLabel,
    QWidget,
)

from money_console.presentation.palettes import (
    TEXT_SCALES,
    Look,
    TextSize,
    ThemeName,
    Tone,
    Vision,
    adapted_look,
)

MATRIX_FONTS = ("Cascadia Mono", "Consolas", "Courier New")
NAVIGATION_INSET = 6  # Space at both sides of the mark of the current section.
FIELD_HEIGHT = 20
# Windows has a font of its own for each of these.
FONT_KINDS = (
    "QAbstractItemView",
    "QHeaderView",
    "QMenu",
    "QMenuBar",
    "QMessageBox",
    "QStatusBar",
    "QTabBar",
    "QTipLabel",
    "QToolButton",
)
FONT_FACTOR, FONT_WEIGHT = "text_factor", "text_weight"
COMPLETIONS_NAME = "completions"  # The list that a text field opens while typing.
_PICTURES = QTemporaryDir()  # Removed when the application ends.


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


def _picture(name: str, size: int, color: str, draw: Callable[[QPainter], None]) -> str:
    """Save a small drawing; a style sheet can only read pictures from files."""
    path = Path(_PICTURES.path()) / f"{name}-{color.lstrip('#')}.png"
    if not path.exists():
        image = QImage(size, size, QImage.Format.Format_ARGB32_Premultiplied)
        image.fill(Qt.GlobalColor.transparent)
        painter = QPainter(image)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        pen = QPen(QColor(color), size * 0.12)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        painter.setPen(pen)
        draw(painter)
        painter.end()
        image.save(str(path))
    return path.as_posix()


def _arrow(color: str, *, up: bool = False) -> str:
    ends, tip = (13, 7) if up else (7, 13)
    points = [QPointF(4, ends), QPointF(10, tip), QPointF(16, ends)]
    return _picture("up" if up else "down", 20, color, lambda p: p.drawPolyline(points))


def _check(color: str) -> str:
    points = [QPointF(7, 17), QPointF(13, 23), QPointF(25, 10)]
    return _picture("check", 32, color, lambda p: p.drawPolyline(points))


def _badge(sign: str, color: str) -> str:
    """Return a round icon for a message, in the colors of the theme instead of Windows' own."""

    def draw(painter: QPainter) -> None:
        circle = QColor(color)
        circle.setAlphaF(0.16)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(circle)
        painter.drawEllipse(QRectF(2, 2, 92, 92))
        painter.setPen(QColor(color))
        font = QFont("Segoe UI")
        font.setPixelSize(54)
        font.setBold(True)
        painter.setFont(font)
        painter.drawText(QRectF(0, 0, 96, 94), Qt.AlignmentFlag.AlignCenter, sign)

    names = {"?": "question", "i": "information", "!": "warning"}
    return _picture(names[sign], 96, color, draw)


def style_sheet(look: Look) -> str:
    """Text colors stay in the palette: a color for every widget would hide the tones."""
    r = look.radius
    return f"""
QPushButton {{
    background: {look.surface}; border: 1px solid {look.outline}; border-radius: {r}px;
    padding: 6px 12px;
}}
QPushButton:hover {{ background: {look.hover}; border-color: {look.accent}; }}
QPushButton:pressed {{ background: {look.selected}; border-color: {look.accent_alt}; }}
QPushButton:checked {{
    background: {look.selected}; color: {look.selected_text}; border-color: {look.accent};
}}
QPushButton:default {{ border-color: {look.accent}; }}
QPushButton:focus {{ border: 2px solid {look.accent}; padding: 5px 11px; }}
QPushButton[primary="true"] {{
    background: {look.accent}; color: {look.window}; border-color: {look.accent};
    font-weight: 600;
}}
QPushButton[primary="true"]:hover {{
    background: {look.heading}; color: {look.window}; border-color: {look.heading};
}}
QPushButton[primary="true"]:focus {{ border-color: {look.accent_alt}; }}
QPushButton[danger="true"] {{ color: {look.danger}; border-color: {look.danger}; }}
QPushButton[danger="true"]:hover {{ background: {look.danger}; color: {look.window}; }}
QPushButton[danger="true"]:focus {{ border-color: {look.accent}; }}
QPushButton:disabled, QPushButton[primary="true"]:disabled {{
    background: transparent; color: {look.faint}; border-color: {look.border};
}}
QLineEdit, QPlainTextEdit, QTextBrowser, QComboBox, QDateEdit, QSpinBox {{
    background: {look.field}; border: 1px solid {look.outline}; border-radius: {r}px;
    padding: 4px 6px;
}}
QLineEdit, QComboBox, QDateEdit, QSpinBox {{ min-height: {scaled(FIELD_HEIGHT)}px; }}
QDateEdit, QSpinBox {{ max-height: {scaled(FIELD_HEIGHT)}px; }}
QTextBrowser {{ border-color: {look.border}; }}
QLineEdit:hover, QPlainTextEdit:hover, QComboBox:hover, QDateEdit:hover, QSpinBox:hover {{
    border-color: {look.placeholder};
}}
QLineEdit:focus, QPlainTextEdit:focus, QComboBox:focus, QDateEdit:focus, QSpinBox:focus {{
    border: 2px solid {look.accent}; padding: 3px 5px;
}}
QLineEdit[proposed="true"], QComboBox[proposed="true"] {{ border-color: {look.accent}; }}
QLineEdit[proposed="true"]:!focus, QComboBox[proposed="true"]:!focus {{ border-style: dashed; }}
QLineEdit[invalid="true"], QComboBox[invalid="true"] {{ border-color: {look.danger}; }}
QLineEdit:disabled, QComboBox:disabled, QDateEdit:disabled, QSpinBox:disabled {{
    background: transparent; color: {look.faint}; border-color: {look.border};
}}
QAbstractSpinBox QLineEdit {{
    background: transparent; border: none; padding: 0; min-height: 0;
}}
QComboBox::drop-down, QDateEdit::drop-down {{
    border: none; background: transparent; width: 20px;
}}
QComboBox::down-arrow, QDateEdit::down-arrow {{
    image: url("{_arrow(look.text)}"); width: 10px; height: 10px;
}}
QComboBox::down-arrow:disabled, QDateEdit::down-arrow:disabled {{
    image: url("{_arrow(look.faint)}");
}}
QSpinBox::up-button, QSpinBox::down-button {{
    subcontrol-origin: border; background: transparent; border: none; width: 22px;
    margin-right: 2px;
}}
QSpinBox::up-button {{ subcontrol-position: top right; margin-top: 2px; }}
QSpinBox::down-button {{ subcontrol-position: bottom right; margin-bottom: 2px; }}
QSpinBox::up-button:hover, QSpinBox::down-button:hover {{
    background: {look.hover}; border-radius: {min(r, 4)}px;
}}
QSpinBox::up-arrow {{ image: url("{_arrow(look.text, up=True)}"); width: 9px; height: 9px; }}
QSpinBox::down-arrow {{ image: url("{_arrow(look.text)}"); width: 9px; height: 9px; }}
QSpinBox::up-arrow:off, QSpinBox::up-arrow:disabled {{
    image: url("{_arrow(look.faint, up=True)}");
}}
QSpinBox::down-arrow:off, QSpinBox::down-arrow:disabled {{ image: url("{_arrow(look.faint)}"); }}
QComboBox {{ combobox-popup: 0; }}
QComboBox QAbstractItemView, QListView#{COMPLETIONS_NAME} {{
    background: {look.surface}; border: 1px solid {look.border}; border-radius: 0;
    padding: 4px; outline: 0;
}}
QComboBox QAbstractItemView::item, QListView#{COMPLETIONS_NAME}::item {{
    min-height: {scaled(26)}px; padding: 0 8px; border-radius: {r // 2}px;
}}
QListView#{COMPLETIONS_NAME} {{ padding: 2px 4px; }}
QListView#{COMPLETIONS_NAME}::item:hover {{ background: {look.hover}; }}
QComboBox QAbstractItemView::item:selected, QListView#{COMPLETIONS_NAME}::item:selected {{
    background: {look.selected}; color: {look.selected_text};
}}
QCheckBox {{ spacing: 8px; }}
QCheckBox::indicator, QAbstractItemView::indicator {{
    width: 15px; height: 15px; background: {look.field}; border: 1px solid {look.outline};
    border-radius: {min(r, 4)}px;
}}
QCheckBox::indicator:hover, QCheckBox::indicator:focus, QAbstractItemView::indicator:hover {{
    border-color: {look.accent};
}}
QCheckBox::indicator:checked, QAbstractItemView::indicator:checked {{
    background: {look.accent}; border-color: {look.accent};
    image: url("{_check(look.window)}");
}}
QCheckBox::indicator:checked:focus {{ border-color: {look.accent_alt}; }}
QCheckBox::indicator:disabled {{ background: transparent; border-color: {look.border}; }}
QCheckBox::indicator:checked:disabled {{ image: url("{_check(look.faint)}"); }}
QTableView, QListWidget {{
    background: {look.field}; border: 1px solid {look.border}; border-radius: {r}px;
}}
QTableView, QListWidget {{ outline: 0; }}
QListWidget::item {{ padding: 2px 4px; }}
QListWidget::item:selected {{ background: {look.selected}; color: {look.selected_text}; }}
QTableView::item {{ padding: 0 4px; }}
QTableView QHeaderView {{ background: transparent; border: none; }}
QCalendarWidget {{ min-width: {scaled(330)}px; min-height: {scaled(230)}px; }}
QCalendarWidget QTableView {{ border: none; border-radius: 0; outline: 0; }}
QCalendarWidget QTableView::item {{ padding: 0; }}
QCalendarWidget QWidget#qt_calendar_navigationbar {{ background: {look.surface}; }}
QCalendarWidget QToolButton {{
    background: transparent; border: none; border-radius: {min(r, 6)}px; padding: 4px 8px;
    font-weight: 600;
}}
QCalendarWidget QToolButton:hover {{ background: {look.hover}; }}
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
    margin: 0 {NAVIGATION_INSET}px; padding: 5px 8px; border-radius: {r // 2}px;
}}
QListWidget#navigation::item:hover {{ background: {look.hover}; }}
QListWidget#navigation::item:selected {{
    background: transparent; color: {look.selected_text};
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
QFrame#toast {{
    background: {look.surface}; border: 1px solid {look.accent}; border-radius: {r}px;
}}
QFrame#toast[warning="true"] {{ border-color: {look.danger}; }}
QMenuBar::item {{ padding: 4px 9px; border-radius: {r // 2}px; background: transparent; }}
QMenuBar::item:selected, QMenu::item:selected {{
    background: {look.selected}; color: {look.selected_text};
}}
QMenu {{ background: {look.surface}; border: 1px solid {look.border}; padding: 4px; }}
QMenu::item {{ padding: 5px 24px 5px 26px; border-radius: {r // 2}px; }}
QMenu::item:disabled {{ color: {look.faint}; background: transparent; }}
QMenu::separator {{ height: 1px; background: {look.border}; margin: 4px 8px; }}
QMenu::indicator {{ width: 13px; height: 13px; left: 7px; }}
QMenu::indicator:checked {{ image: url("{_check(look.accent)}"); }}
QTabWidget::pane {{ border: 1px solid {look.border}; border-radius: {r}px; }}
QTabBar {{ qproperty-drawBase: 0; }}
QTabBar::tab {{
    background: transparent; border: none; border-bottom: 2px solid transparent;
    border-top-left-radius: {r // 2}px; border-top-right-radius: {r // 2}px;
    padding: 6px 14px; margin: 0 2px 4px 2px;
}}
QTabBar::tab:hover {{ background: {look.hover}; }}
QTabBar::tab:selected {{ color: {look.heading}; border-bottom-color: {look.accent}; }}
QTabBar::tab:focus {{ background: {look.hover}; }}
QMessageBox {{
    messagebox-question-icon: url("{_badge("?", look.accent)}");
    messagebox-information-icon: url("{_badge("i", look.accent)}");
    messagebox-warning-icon: url("{_badge("!", look.danger)}");
}}
QToolTip {{
    background: {look.surface}; color: {look.text}; border: 1px solid {look.accent};
    padding: 4px;
}}
QScrollBar:vertical {{ width: 10px; background: transparent; margin: 0; }}
QScrollBar:horizontal {{ height: 10px; background: transparent; margin: 0; }}
QScrollBar::handle {{ background: {look.border}; border-radius: 3px; margin: 2px; }}
QScrollBar::handle:vertical {{ min-height: 24px; }}
QScrollBar::handle:horizontal {{ min-width: 24px; }}
QScrollBar::handle:hover {{ background: {look.accent}; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: none; }}
""" + (_console_style(look) if look.is_console else "")


def _console_style(look: Look) -> str:
    # The font goes here because Qt drops a new application font when a style sheet follows it.
    fonts = ", ".join(f'"{name}"' for name in MATRIX_FONTS)
    return f"""
QWidget {{ font-family: {fonts}, monospace; }}
QPushButton:hover {{ color: {look.accent}; }}
QPushButton:focus, QPushButton:default {{ border-color: {look.accent_alt}; }}
QPushButton[primary="true"]:hover {{ color: {look.window}; }}
QHeaderView::section {{ color: {look.accent}; border-bottom: 1px solid {look.accent_alt}; }}
QListWidget#navigation::item:selected {{ color: {look.accent}; }}
QTabBar::tab:selected {{ border-bottom-color: {look.accent_alt}; }}
StatTile {{ border-top: 2px solid {look.accent_alt}; }}
"""


_active = ThemeName.SYSTEM
_vision = Vision()
_shown: tuple[ThemeName, Vision] | None = None  # "system" resolves to light or dark.
_look = adapted_look(ThemeName.LIGHT, _vision)
_first_points: float | None = None  # The size of the texts that Windows asks for.
_watching = False


def active_theme() -> ThemeName:
    return _active


def active_vision() -> Vision:
    return _vision


def shown_look() -> Look:
    """Return the look on screen, once Automatic is resolved."""
    return _look


def is_matrix() -> bool:
    return _active is ThemeName.MATRIX


def tone_color(tone: Tone) -> QColor:
    return QColor(_look.tones[tone])


def text_scale() -> float:
    return TEXT_SCALES[_vision.text_size]


def scaled(pixels: int) -> int:
    """Return a size that must grow with the texts."""
    return round(pixels * text_scale())


def apply_theme(app: QApplication, name: ThemeName, vision: Vision | None = None) -> None:
    """Change the look of the whole application, including the windows already open.

    Without `vision`, what the person chose to read better stays as it is.
    """
    global _active, _vision, _watching
    if not _watching:
        _watching = True
        # "Automatic" must follow Windows when it changes between light and dark.
        app.styleHints().colorSchemeChanged.connect(lambda _scheme: _follow_system(app))
    _active = name
    _vision = vision or _vision
    schemes = {
        ThemeName.SYSTEM: Qt.ColorScheme.Unknown,
        ThemeName.LIGHT: Qt.ColorScheme.Light,
    }
    # The dark scheme also gives the console theme a dark title bar.
    app.styleHints().setColorScheme(schemes.get(name, Qt.ColorScheme.Dark))
    _show(app, _resolve(app, name))


def apply_preferences(app: QApplication, ui: Mapping[str, object]) -> None:
    """Use the look saved in the preferences; a value that is not valid raises ValueError."""
    vision = Vision(
        text_size=TextSize(ui.get("text_size", TextSize.NORMAL)),
        high_contrast=ui.get("high_contrast") is True,
        warm=ui.get("warm_colors") is True,
    )
    apply_theme(app, ThemeName(ui.get("theme", ThemeName.SYSTEM)), vision)


def _resolve(app: QApplication, name: ThemeName) -> ThemeName:
    if name is not ThemeName.SYSTEM:
        return name
    dark = app.styleHints().colorScheme() == Qt.ColorScheme.Dark
    return ThemeName.DARK if dark else ThemeName.LIGHT


def _follow_system(app: QApplication) -> None:
    if _active is ThemeName.SYSTEM:
        _show(app, _resolve(app, _active))


def _show(app: QApplication, name: ThemeName) -> None:
    global _shown, _look
    if _shown == (name, _vision) and app.styleSheet():
        return
    _shown = (name, _vision)
    _look = adapted_look(name, _vision)
    app.setStyleSheet("")  # Drop what the previous sheet left on each widget.
    if app.style().name() != "fusion":
        app.setStyle("Fusion")
    app.setPalette(_palette(_look))
    resized = _set_font(app)
    app.setStyleSheet(style_sheet(_look))
    # What follows goes after the sheet, which gives back to each part the size it had before.
    if resized or text_scale() > 1:
        for kind in FONT_KINDS:
            app.setFont(app.font(), kind)
    for widget in app.allWidgets():
        if widget.property(FONT_FACTOR) is not None:
            _resize_font(widget)
        # A list or calendar already opened would keep the colors of the previous theme.
        if isinstance(widget, QComboBox):
            widget.view().setPalette(QPalette())
        elif isinstance(widget, QCalendarWidget):
            style_calendar(widget)


def _set_font(app: QApplication) -> bool:
    """Give the texts their size, and tell whether it changed."""
    global _first_points
    font = QFont(app.font())
    if _first_points is None:
        _first_points = font.pointSizeF()
    points = _first_points * text_scale()
    if abs(font.pointSizeF() - points) < 0.05:
        return False
    font.setPointSizeF(points)
    app.setFont(font)
    return True


def set_text_factor(
    widget: QWidget, factor: float, weight: QFont.Weight = QFont.Weight.Normal
) -> None:
    """Give a text its own size, relative to the others; the family is inherited."""
    widget.setProperty(FONT_FACTOR, factor)
    widget.setProperty(FONT_WEIGHT, weight.value)
    _resize_font(widget)


def _resize_font(widget: QWidget) -> None:
    font = QFont()
    font.setPointSizeF(font.pointSizeF() * widget.property(FONT_FACTOR))
    font.setWeight(QFont.Weight(widget.property(FONT_WEIGHT)))
    if is_matrix():
        font.setFamilies(MATRIX_FONTS)  # A font set after the sheet loses the one of the sheet.
    widget.setFont(font)


def style_calendar(calendar: QCalendarWidget) -> None:
    """Mark the weekend and today with the colors of the theme; Qt paints them pure red."""
    calendar.setPalette(QPalette())
    weekend = QTextCharFormat()
    weekend.setForeground(tone_color(Tone.MUTED))
    for day in (Qt.DayOfWeek.Saturday, Qt.DayOfWeek.Sunday):
        calendar.setWeekdayTextFormat(day, weekend)
    today = QTextCharFormat()
    today.setForeground(QColor(shown_look().accent))
    today.setFontWeight(QFont.Weight.Bold)
    today.setFontUnderline(True)
    calendar.setDateTextFormat(QDate(), QTextCharFormat())  # Another day was today before.
    calendar.setDateTextFormat(QDate.currentDate(), today)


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


def is_light() -> bool:
    """True when the theme on screen is the light one, chosen or given by Windows."""
    return not is_matrix() and QColor(shown_look().window).lightness() > 128


class Heading(QLabel):
    """Title of a page, written like a prompt in the console theme."""

    def __init__(self, title: str, parent: QWidget) -> None:
        super().__init__(parent)
        self._title = title
        self.setObjectName("heading")
        self.setAccessibleName(title)
        set_text_factor(self, 1.6, QFont.Weight.Bold)
        self._sync_text()

    def changeEvent(self, event: QEvent) -> None:  # noqa: N802
        super().changeEvent(event)
        if event.type() == QEvent.Type.StyleChange:
            self._sync_text()

    def _sync_text(self) -> None:
        self.setText(f"> {self._title}_" if is_matrix() else self._title)
