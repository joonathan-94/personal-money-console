"""Reusable widgets shared by pages and dialogs."""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Any

from PySide6.QtCore import (
    QAbstractTableModel,
    QDate,
    QEasingCurve,
    QEvent,
    QModelIndex,
    QRectF,
    QSize,
    Qt,
    QTimer,
    QVariantAnimation,
    Signal,
    SignalInstance,
)
from PySide6.QtGui import (
    QColor,
    QContextMenuEvent,
    QFont,
    QKeyEvent,
    QMouseEvent,
    QPainter,
    QPaintEvent,
    QPalette,
    QRegion,
    QResizeEvent,
    QShowEvent,
    QWheelEvent,
)
from PySide6.QtWidgets import (
    QAbstractItemView,
    QButtonGroup,
    QComboBox,
    QDateEdit,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMenu,
    QMessageBox,
    QPushButton,
    QSizePolicy,
    QSpinBox,
    QStyledItemDelegate,
    QStyleOptionViewItem,
    QTableView,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from money_console.application.errors import NeedsConfirmationError
from money_console.presentation.errors import EXPECTED_ERRORS, error_message
from money_console.presentation.formatting import (
    InputError,
    format_count,
    format_decimal,
    parse_decimal,
)
from money_console.presentation.help import add_help_key
from money_console.presentation.motion import motion
from money_console.presentation.palettes import Tone
from money_console.presentation.task_runner import TaskRunner
from money_console.presentation.theme import (
    ToneLabel,
    scaled,
    set_text_factor,
    shown_look,
    style_calendar,
    tone_color,
)

CELL_PADDING = 20
BAR_HEIGHT = 3
PERCENT_ROLE = Qt.ItemDataRole.UserRole
FILL_MS = 500
MEASURED_ROWS = 100  # A whole page; measuring more only makes the window slower.
EMPTY_TEXT_WIDTH = 460
FORM_WIDTH = 398
NOTE_WIDTH = 300
VISIBLE_CHOICES = 14
POPUP_MARGIN = 28  # Borders and scroll bar.
SAVING_DELAY_MS = 250  # Most saves end before, and a flash would only distract.
TYPING_DELAY_MS = 300
READING_DELAY_MS = 500


@dataclass(frozen=True, slots=True)
class Column[T]:
    title: str
    text: Callable[[T], str]
    numeric: bool = False
    color: Callable[[T], Tone | None] | None = None
    percent: Callable[[T], Decimal] | None = None  # Draws a bar under the text.


class RecordTableModel[T](QAbstractTableModel):
    def __init__(
        self,
        columns: Sequence[Column[T]],
        is_muted: Callable[[T], bool],
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._columns = columns
        self._is_muted = is_muted
        self.records: Sequence[T] = ()

    def set_records(self, records: Sequence[T]) -> None:
        self.beginResetModel()
        self.records = records
        self.endResetModel()

    def rowCount(self, parent: QModelIndex | None = None) -> int:  # noqa: N802
        return 0 if parent is not None and parent.isValid() else len(self.records)

    def columnCount(self, parent: QModelIndex | None = None) -> int:  # noqa: N802
        return 0 if parent is not None and parent.isValid() else len(self._columns)

    def data(self, index: QModelIndex, role: int = Qt.ItemDataRole.DisplayRole) -> Any:
        if not index.isValid():
            return None
        record, column = self.records[index.row()], self._columns[index.column()]
        if role == Qt.ItemDataRole.DisplayRole:
            return column.text(record)
        if role == Qt.ItemDataRole.ToolTipRole and not column.numeric:
            return column.text(record)  # A narrow column cuts it off.
        if role == Qt.ItemDataRole.TextAlignmentRole and column.numeric:
            return Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        if role == Qt.ItemDataRole.ForegroundRole:
            tone = column.color(record) if column.color else None
            if self._is_muted(record):
                tone = Tone.MUTED
            return tone_color(tone) if tone else None
        if role == PERCENT_ROLE and column.percent is not None:
            return float(column.percent(record))
        return None

    def headerData(  # noqa: N802
        self,
        section: int,
        orientation: Qt.Orientation,
        role: int = Qt.ItemDataRole.DisplayRole,
    ) -> Any:
        if orientation != Qt.Orientation.Horizontal:
            return None
        if role == Qt.ItemDataRole.DisplayRole:
            return self._columns[section].title
        if role == Qt.ItemDataRole.TextAlignmentRole:
            side = (
                Qt.AlignmentFlag.AlignRight
                if self._columns[section].numeric
                else Qt.AlignmentFlag.AlignLeft
            )
            return side | Qt.AlignmentFlag.AlignVCenter
        return None


class _CellDelegate(QStyledItemDelegate):
    """Reserves the cell margins, so values are never cut, and draws the bars.

    The row under the mouse is painted whole: a style sheet can only mark one cell.
    """

    def sizeHint(self, option: QStyleOptionViewItem, index: QModelIndex) -> QSize:  # noqa: N802
        return super().sizeHint(option, index) + QSize(CELL_PADDING, 0)

    def paint(self, painter: QPainter, option: QStyleOptionViewItem, index: QModelIndex) -> None:
        table = self.parent()
        if index.row() == table.hovered_row and not table.selectionModel().isRowSelected(
            index.row()
        ):
            painter.fillRect(option.rect, QColor(shown_look().hover))
        super().paint(painter, option, index)
        percent = index.data(PERCENT_ROLE)
        if percent is None:
            return
        filled = self.parent().bar_fill
        area = QRectF(option.rect).adjusted(6, 0, -6, -4)
        area.setTop(area.bottom() - BAR_HEIGHT)
        tone = index.data(Qt.ItemDataRole.ForegroundRole)
        color = QColor(tone or option.palette.color(QPalette.ColorRole.Accent))
        track = QColor(color)
        track.setAlphaF(0.2)
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(track)
        painter.drawRoundedRect(area, BAR_HEIGHT / 2, BAR_HEIGHT / 2)
        if percent > 0:
            area.setWidth(max(area.width() * min(percent, 100) / 100 * filled, BAR_HEIGHT))
            painter.setBrush(color)
            painter.drawRoundedRect(area, BAR_HEIGHT / 2, BAR_HEIGHT / 2)
        painter.restore()


class RecordTable[T](QTableView):
    """Read-only table that shows one record per row and keeps the selection on refresh.

    What its buttons do is also in the menu of the right button and in the keyboard.
    """

    selection_changed = Signal()

    def __init__(
        self,
        columns: Sequence[Column[T]],
        *,
        stretch: int | tuple[int, ...],
        is_muted: Callable[[T], bool] = lambda _record: False,
        empty_text: str = "",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._empty_text = empty_text
        self._actions: tuple[QPushButton, ...] = ()
        self._delete_action: QPushButton | None = None
        self._show_history: Callable[[T], object] | None = None
        self.hovered_row = -1
        self.bar_fill = 1.0  # Part of each bar that is drawn while they are filling.
        self._has_bars = any(column.percent is not None for column in columns)
        self._filling = QVariantAnimation(self)
        self._filling.setStartValue(0.0)
        self._filling.setEndValue(1.0)
        self._filling.setDuration(FILL_MS)
        self._filling.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._filling.valueChanged.connect(self._fill_bars)
        self.setMouseTracking(True)
        self._model = RecordTableModel(columns, is_muted, self)
        self.setModel(self._model)
        self.setItemDelegate(_CellDelegate(self))
        self.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.setAlternatingRowColors(True)
        self.setShowGrid(False)
        self.setWordWrap(False)  # Rows have one line: a long text ends in an ellipsis.
        self.setTabKeyNavigation(False)
        self.verticalHeader().hide()
        header = self.horizontalHeader()
        header.setHighlightSections(False)
        header.setTextElideMode(Qt.TextElideMode.ElideRight)
        header.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        header.setResizeContentsPrecision(MEASURED_ROWS)
        for section in (stretch,) if isinstance(stretch, int) else stretch:
            header.setSectionResizeMode(section, QHeaderView.ResizeMode.Stretch)
        self.selectionModel().selectionChanged.connect(lambda *_: self.selection_changed.emit())

    @property
    def records(self) -> Sequence[T]:
        return self._model.records

    def set_records(self, records: Sequence[T]) -> None:
        selected = self.selected()
        changed = list(records) != list(self.records)
        if self.records and changed:
            motion().fade(self)
        if changed and self._has_bars and motion().enabled and self.isVisible():
            self._filling.start()
        self.hovered_row = -1
        self._model.set_records(records)
        if selected is not None:
            self.select(selected.id)
        self.selection_changed.emit()

    def set_actions(self, *buttons: QPushButton, delete: QPushButton | None = None) -> None:
        """Offer these buttons on a row: the first enabled one with Enter, `delete` with Supr."""
        self._actions = buttons if delete is None else (*buttons, delete)
        self._delete_action = delete

    def set_history(self, show: Callable[[T], object]) -> None:
        """Offer what happened to a row, in the menu of the right button."""
        self._show_history = show

    def build_menu(self) -> QMenu:
        """Return what can be done now with the selected row."""
        menu = QMenu(self)
        for button in self._actions:
            if button.isEnabled() and not button.isHidden():
                if button is self._delete_action and not menu.isEmpty():
                    menu.addSeparator()
                menu.addAction(button.text()).triggered.connect(button.click)
        if self._show_history is not None:
            show, record = self._show_history, self.selected()
            menu.addSeparator()
            menu.addAction("Ver historial").triggered.connect(lambda: show(record))
        return menu

    def contextMenuEvent(self, event: QContextMenuEvent) -> None:  # noqa: N802
        # The press of the right button has already chosen the row under it, if there is one.
        with_mouse = event.reason() == QContextMenuEvent.Reason.Mouse
        if self.selected() is None or (with_mouse and not self.indexAt(event.pos()).isValid()):
            return
        menu = self.build_menu()
        menu.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        if not menu.isEmpty():
            menu.popup(event.globalPos())

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802
        button = None
        if self.selected() is not None:
            if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
                enabled = (b for b in self._actions if b.isEnabled() and not b.isHidden())
                button = next(enabled, None)
                button = None if button is self._delete_action else button
            elif event.key() == Qt.Key.Key_Delete:
                button = self._delete_action
        if button is None:
            super().keyPressEvent(event)
        elif button.isEnabled() and not event.isAutoRepeat():
            button.click()

    def mouseMoveEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        super().mouseMoveEvent(event)
        self._hover(self.rowAt(round(event.position().y())))

    def leaveEvent(self, event: QEvent) -> None:  # noqa: N802
        super().leaveEvent(event)
        self._hover(-1)

    def wheelEvent(self, event: QWheelEvent) -> None:  # noqa: N802
        super().wheelEvent(event)
        self._hover(self.rowAt(round(event.position().y())))

    def _fill_bars(self, part: float) -> None:
        self.bar_fill = part
        self.viewport().update()

    def resizeEvent(self, event: QResizeEvent) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._round_corners()

    def changeEvent(self, event: QEvent) -> None:  # noqa: N802
        super().changeEvent(event)
        if event.type() == QEvent.Type.StyleChange:
            self._round_corners()

    def _round_corners(self) -> None:
        """Leave out of the rows the lower corners, which belong to the rounded border."""
        area = self.viewport().rect()
        side = max(shown_look().radius - 1, 0)
        shape = QRegion(area)
        left, top, bottom = area.left(), area.bottom() + 1 - 2 * side, area.bottom() + 1 - side
        right = area.right() + 1 - 2 * side
        corners = [(left, left)]
        if not self.verticalScrollBar().isVisible():
            corners.append((right + side, right))
        for corner, circle in corners:
            square = QRegion(corner, bottom, side, side)
            shape -= square - QRegion(circle, top, 2 * side, 2 * side, QRegion.RegionType.Ellipse)
        self.viewport().setMask(shape)

    def _hover(self, row: int) -> None:
        if row != self.hovered_row:
            self.hovered_row = row
            self.viewport().update()

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802
        super().paintEvent(event)
        if self._empty_text and not self.records:
            painter = QPainter(self.viewport())
            painter.setPen(self.palette().color(QPalette.ColorRole.PlaceholderText))
            area = self.viewport().rect().adjusted(12, 8, -12, -8)
            flags = Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap
            painter.drawText(area, flags, self._empty_text)

    def fit_height(self) -> None:
        """Take the height of the current rows, for short tables that must not scroll."""
        rows = sum(self.rowHeight(row) for row in range(len(self.records)))
        self.setFixedHeight(rows + self.horizontalHeader().sizeHint().height() + 4)

    def select(self, record_id: int) -> None:
        for row, record in enumerate(self.records):
            if record.id == record_id:
                self.selectRow(row)
                return

    def selected(self) -> T | None:
        rows = self.selectionModel().selectedRows()
        return self.records[rows[0].row()] if rows else None


def mark(widget: QWidget, name: str, value: bool = True) -> None:
    """Change a property the style sheet looks at, in a widget that may already have its look."""
    widget.setProperty(name, value)
    widget.style().unpolish(widget)
    widget.style().polish(widget)


def make_primary(button: QPushButton) -> None:
    """Fill the main button of a dialog."""
    mark(button, "primary")


class PrimaryButton(QPushButton):
    """What most people come to do in a section, filled with the accent color."""

    def __init__(self, text: str, parent: QWidget) -> None:
        super().__init__(text, parent)
        self.setProperty("primary", True)


class Card(QFrame):
    """Framed area with a title above its content."""

    def __init__(self, title: str, content: QWidget, parent: QWidget) -> None:
        super().__init__(parent)
        self.setObjectName("card")
        self.title_label = QLabel(title, self)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 8, 8, 4)
        layout.setSpacing(2)
        layout.addWidget(self.title_label)
        layout.addWidget(content, 1)


class EmptyState(QWidget):
    """What a section shows when it has nothing yet: what it is for and how to begin."""

    def __init__(
        self,
        text: str,
        parent: QWidget,
        *actions: tuple[str, Callable[[], object]],
        title: str = "",
    ) -> None:
        super().__init__(parent)
        self.title_label = QLabel(title, self)
        self.title_label.setObjectName("heading")
        set_text_factor(self.title_label, 1.4, QFont.Weight.Bold)
        self.text_label = QLabel(text, self)
        self.text_label.setWordWrap(True)
        self.text_label.setFixedWidth(EMPTY_TEXT_WIDTH)
        for label in (self.title_label, self.text_label):
            label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        row = QHBoxLayout()
        row.addStretch()
        self.buttons: list[QPushButton] = []
        for caption, action in actions:
            button = QPushButton(caption, self) if self.buttons else PrimaryButton(caption, self)
            button.clicked.connect(lambda _checked=False, run=action: run())
            row.addWidget(button)
            self.buttons.append(button)
        row.addStretch()
        layout = QVBoxLayout(self)
        layout.setSpacing(14)
        layout.addStretch(2)
        for label in (self.title_label, self.text_label):
            # Stretches, not an alignment: that would ignore the height of the wrapped lines.
            centered = QHBoxLayout()
            centered.addStretch()
            centered.addWidget(label)
            centered.addStretch()
            layout.addLayout(centered)
        if not title:
            self.title_label.hide()
        layout.addLayout(row)
        layout.addStretch(3)


class Note(ToneLabel):
    """Short explanation under the field of a form, as wide as the form.

    One whose text changes keeps the room of its `lines` from the beginning: the rows below
    must not move while the user is filling them in.
    """

    def __init__(self, text: str = "", parent: QWidget | None = None, *, lines: int = 1) -> None:
        super().__init__(Tone.MUTED, text, parent)
        policy = QSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        policy.setHeightForWidth(True)
        self.setSizePolicy(policy)
        if lines > 1:
            self.setMinimumHeight(self.fontMetrics().lineSpacing() * lines)
            self.setAlignment(Qt.AlignmentFlag.AlignTop)

    def sizeHint(self) -> QSize:  # noqa: N802
        # The one of QLabel assumes a narrow column and leaves a gap around short texts.
        width = min(self.fontMetrics().horizontalAdvance(self.text()) + 4, scaled(NOTE_WIDTH))
        return QSize(width, self.heightForWidth(width))


class AmountEdit(QLineEdit):
    """Number field with Chilean format; normalizes the text when leaving the field."""

    def __init__(self, parent: QWidget | None = None, *, placeholder: str = "0") -> None:
        super().__init__(parent)
        self.setPlaceholderText(placeholder)
        self.setAlignment(Qt.AlignmentFlag.AlignRight)
        self.editingFinished.connect(self._normalize)

    def value(self) -> Decimal:
        try:
            return parse_decimal(self.text())
        except InputError as exc:
            exc.field = self
            raise

    @property
    def is_empty(self) -> bool:
        return not self.text().strip()

    def value_or_none(self) -> Decimal | None:
        return None if self.is_empty else self.value()

    def set_value(self, value: Decimal | None) -> None:
        self.setText("" if value is None else format_decimal(value))

    def _normalize(self) -> None:
        try:
            value = self.value()
        except InputError:
            return
        # Written another way it is the same amount, so nobody needs to hear of a change.
        blocked = self.blockSignals(True)
        self.set_value(value)
        self.blockSignals(blocked)


def _scroll_past(field: QWidget, event: QWheelEvent, handle: Callable[[QWheelEvent], None]) -> None:
    """Change a value with the wheel only in the field being used, never when passing over it."""
    if field.hasFocus():
        handle(event)
    else:
        event.ignore()


class NumberEdit(QSpinBox):
    """Whole number between two limits."""

    def __init__(self, low: int, high: int, value: int, parent: QWidget) -> None:
        super().__init__(parent)
        self.setRange(low, high)
        self.setValue(value)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

    def wheelEvent(self, event: QWheelEvent) -> None:  # noqa: N802
        _scroll_past(self, event, super().wheelEvent)


class DateEdit(QDateEdit):
    def __init__(self, value: date | None = None, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setCalendarPopup(True)
        self.setDisplayFormat("dd-MM-yyyy")
        self.set_value(value or date.today())
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        # Not before: creating a calendar for every date would slow the forms down.
        style_calendar(self.calendarWidget())
        super().mousePressEvent(event)

    def wheelEvent(self, event: QWheelEvent) -> None:  # noqa: N802
        _scroll_past(self, event, super().wheelEvent)

    def value(self) -> date:
        return self.date().toPython()

    def set_value(self, value: date) -> None:
        self.setDate(QDate(value.year, value.month, value.day))


class ChoiceBox(QComboBox):
    """Combo box that maps visible labels to Python values."""

    def __init__(self, choices: Mapping[Any, str], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._values: list[Any] = []
        self.setItemDelegate(QStyledItemDelegate(self))  # The one of Qt ignores the style.
        self.setMaxVisibleItems(VISIBLE_CHOICES)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.set_choices(choices)

    def wheelEvent(self, event: QWheelEvent) -> None:  # noqa: N802
        _scroll_past(self, event, super().wheelEvent)

    def showPopup(self) -> None:  # noqa: N802
        # The list may be wider than the box, so no name is cut.
        self.view().setMinimumWidth(self.view().sizeHintForColumn(0) + POPUP_MARGIN)
        super().showPopup()

    def set_choices(self, choices: Mapping[Any, str]) -> None:
        """Replace the options, keeping the current value when it is still available.

        It emits no signals: pages refresh their filters with each result, and a signal
        here would make them query again without end.
        """
        current = self.value()
        self.blockSignals(True)
        self.clear()
        self._values = list(choices)
        self.addItems(list(choices.values()))
        self.set_value(current)
        self.blockSignals(False)

    @property
    def is_empty(self) -> bool:
        return self.value() is None

    def value(self) -> Any:
        index = self.currentIndex()
        return self._values[index] if 0 <= index < len(self._values) else None

    def set_value(self, value: Any) -> None:
        if value in self._values:
            self.setCurrentIndex(self._values.index(value))


class Segments(QWidget):
    """A few choices always in sight, as buttons of which one is pressed."""

    changed = Signal()

    def __init__(self, choices: Mapping[Any, str], parent: QWidget) -> None:
        super().__init__(parent)
        self._choices = dict(choices)
        self._group = QButtonGroup(self)  # Only one of its buttons can be pressed.
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        for number, label in enumerate(choices.values()):
            button = QPushButton(label, self)
            button.setCheckable(True)
            button.setAutoExclusive(True)  # A screen reader says so, instead of a check box.
            button.setAutoDefault(False)
            button.setChecked(number == 0)
            self._group.addButton(button, number)
            row.addWidget(button)
        row.addStretch()
        self._group.idClicked.connect(lambda _number: self.changed.emit())

    def value(self) -> Any:
        return list(self._choices)[self._group.checkedId()]

    def set_value(self, value: Any) -> None:
        self._group.button(list(self._choices).index(value)).click()

    def set_counts(self, counts: Mapping[Any, int]) -> None:
        """Say how much there is behind each button."""
        for button, (value, label) in zip(
            self._group.buttons(), self._choices.items(), strict=True
        ):
            count = counts.get(value)
            button.setText(label if count is None else f"{label} ({format_count(count)})")


class TypingPause(QTimer):
    """Waits until the user stops typing in some fields to do what takes longer."""

    def __init__(self, action: Callable[[], object], *fields: QLineEdit, parent: QWidget) -> None:
        super().__init__(parent)
        self.setSingleShot(True)
        self.setInterval(TYPING_DELAY_MS)
        self.timeout.connect(action)
        for field in fields:
            field.textChanged.connect(lambda _text: self.start())


class Tabs(QTabWidget):
    """Tabs whose content turns into the next one."""

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self._previous: QWidget | None = None
        self.currentChanged.connect(self._turn)

    def _turn(self, _index: int) -> None:
        previous, self._previous = self._previous, self.currentWidget()
        if previous is not None and self._previous is not None:
            motion().fade_from(previous, self._previous)


class FormDialog(QDialog):
    """Dialog that saves in a worker thread and stays open while there are errors."""

    help_topic = ""
    completed = Signal(object)

    def __init__(
        self, title: str, runner: TaskRunner, parent: QWidget, *, accept_text: str = "Guardar"
    ) -> None:
        super().__init__(parent)
        self._runner = runner
        self._saving = False
        self._stay_open = False
        self.is_confirmed = False
        """The user has read what looks like a mistake and saves it all the same."""
        self._invalid: QWidget | None = None
        self._saving_timer = QTimer(self)
        self._saving_timer.setSingleShot(True)
        self._saving_timer.setInterval(SAVING_DELAY_MS)
        self._saving_timer.timeout.connect(lambda: self.accept_button.setText("Un momento…"))
        self.setWindowTitle(title)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        add_help_key(self)

        layout = QVBoxLayout(self)
        layout.setSpacing(12)
        # A minimum width of the window would cut the wider rows that are shown later.
        layout.addStrut(FORM_WIDTH)
        self.form = QFormLayout()
        self.form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.ExpandingFieldsGrow)
        layout.addLayout(self.form)
        self.error_label = ToneLabel(Tone.NEGATIVE, parent=self)
        self.error_label.hide()
        layout.addWidget(self.error_label)

        self.buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel, self
        )
        self._accept_text = accept_text
        self.accept_button = self.buttons.button(QDialogButtonBox.StandardButton.Save)
        self.accept_button.setText(accept_text)
        make_primary(self.accept_button)
        self.buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("Cancelar")
        self.buttons.accepted.connect(lambda: self.submit())
        self.buttons.rejected.connect(self.reject)
        layout.addWidget(self.buttons)

    def build_operation(self) -> Callable[[], Any]:
        """Read the widgets and return the use case call to run outside the UI thread."""
        raise NotImplementedError

    def showEvent(self, event: QShowEvent) -> None:  # noqa: N802
        super().showEvent(event)
        # Otherwise Qt chooses the main button, which forces a click before typing.
        if not event.spontaneous() and self.focusWidget() is None:
            field = self._first_field()
            if field is not None:
                field.setFocus(Qt.FocusReason.TabFocusReason)

    def _first_field(self) -> QWidget | None:
        for row in range(self.form.rowCount()):
            item = self.form.itemAt(row, QFormLayout.ItemRole.FieldRole)
            field = item.widget() if item is not None else None
            if (
                field is not None
                and field.isVisible()
                and field.isEnabled()
                and field.focusPolicy() & Qt.FocusPolicy.TabFocus
            ):
                return field
        return None

    def offer_another(self) -> None:
        """Add a button that saves and leaves the form ready for the next record."""
        self.another_button = self.buttons.addButton(
            "Guardar y agregar otro", QDialogButtonBox.ButtonRole.ActionRole
        )
        self.another_button.clicked.connect(lambda: self.submit(stay_open=True))

    def prepare_another(self) -> None:
        """Clear what changes from one record to the next."""
        raise NotImplementedError

    def submit(self, *, stay_open: bool = False) -> None:
        if self._saving:
            return
        self._stay_open = stay_open
        self._set_invalid(None)
        try:
            operation = self.build_operation()
        except EXPECTED_ERRORS as exc:
            self.show_error(error_message(exc))
            field = getattr(exc, "field", None)
            if isinstance(field, QWidget):
                self._set_invalid(field)
            return
        self._set_saving(True)
        self._runner.run(operation, self._handle_success, self.handle_failure, owner=self)

    def handle_failure(self, exc: Exception) -> None:
        self._set_saving(False)
        if isinstance(exc, NeedsConfirmationError):
            self._ask(str(exc))
        else:
            self.show_error(error_message(exc))

    def _ask(self, question: str) -> None:
        """Show what looks like a mistake. Saving again goes ahead with it."""
        self.is_confirmed = True
        self.accept_button.setText(f"{self._accept_text} igual")
        self._show_message(question, Tone.WARNING)
        # The second click of a double one would answer before reading.
        self.buttons.setEnabled(False)
        QTimer.singleShot(READING_DELAY_MS, self, lambda: self.buttons.setEnabled(not self._saving))

    def ask_again_after(self, *changes: SignalInstance) -> None:
        """Forget the confirmation when something that can be a mistake changes."""
        for change in changes:
            change.connect(self._forget_confirmation)

    def _forget_confirmation(self) -> None:
        if self.is_confirmed and not self._saving:
            self.is_confirmed = False
            self.accept_button.setText(self._accept_text)
            self.error_label.hide()

    def _set_invalid(self, field: QWidget | None) -> None:
        """Point at the field to correct until the next attempt."""
        if self._invalid is not None:
            mark(self._invalid, "invalid", False)
        self._invalid = field
        if field is not None:
            mark(field, "invalid")
            field.setFocus(Qt.FocusReason.OtherFocusReason)

    def show_error(self, text: str) -> None:
        self._show_message(text, Tone.NEGATIVE)

    def _show_message(self, text: str, tone: Tone) -> None:
        self.error_label.set_tone(tone)
        self.error_label.setText(text)
        self.error_label.show()
        self.make_room()
        motion().appear(self.error_label)

    def make_room(self) -> None:
        """Grow after showing more: Qt does not, and the new text would be cut."""
        self.layout().activate()  # Otherwise it answers with the texts of before.
        needed = self.layout().totalHeightForWidth(self.width())
        if self.isVisible() and needed > self.height():
            self.resize(self.width(), needed)

    def reject(self) -> None:
        if not self._saving:
            super().reject()

    def _handle_success(self, result: object) -> None:
        self._saving = self.is_confirmed = False
        self.completed.emit(result)
        if self._stay_open:
            self._set_saving(False)
            self.prepare_another()
            self._show_message("Guardado. Ya puedes registrar el siguiente.", Tone.POSITIVE)
        else:
            self.accept()

    def _set_saving(self, saving: bool) -> None:
        self._saving = saving
        self.buttons.setEnabled(not saving)
        if saving:
            self.error_label.hide()
            self._saving_timer.start()
        else:
            self._saving_timer.stop()
            self.accept_button.setText(self._accept_text)


def confirm(
    parent: QWidget, title: str, question: str, accept_text: str, *, danger: bool = False
) -> bool:
    """Ask before doing something; `danger` marks what loses data or cannot be undone."""
    icon = QMessageBox.Icon.Warning if danger else QMessageBox.Icon.Question
    box = QMessageBox(icon, title, question, parent=parent)
    accept = box.addButton(accept_text, QMessageBox.ButtonRole.AcceptRole)
    mark(accept, "danger" if danger else "primary")
    cancel = box.addButton("Cancelar", QMessageBox.ButtonRole.RejectRole)
    box.setDefaultButton(cancel)
    box.exec()
    return box.clickedButton() is accept


def show_failure(parent: QWidget, exc: Exception) -> None:
    QMessageBox.warning(parent, "No se pudo completar la acción", error_message(exc))
