"""Reusable widgets shared by pages and dialogs."""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Any

from PySide6.QtCore import QAbstractTableModel, QDate, QModelIndex, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPaintEvent, QPalette, QShowEvent
from PySide6.QtWidgets import (
    QAbstractItemView,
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
    QMessageBox,
    QPushButton,
    QSizePolicy,
    QStyledItemDelegate,
    QStyleOptionViewItem,
    QTableView,
    QVBoxLayout,
    QWidget,
)

from money_console.presentation.errors import EXPECTED_ERRORS, error_message
from money_console.presentation.formatting import InputError, format_decimal, parse_decimal
from money_console.presentation.help import add_help_key
from money_console.presentation.task_runner import TaskRunner
from money_console.presentation.theme import Tone, ToneLabel, tone_color

CELL_PADDING = 20
BAR_HEIGHT = 3
PERCENT_ROLE = Qt.ItemDataRole.UserRole
MEASURED_ROWS = 100  # A whole page; measuring more only makes the window slower.
EMPTY_TEXT_WIDTH = 460
NOTE_WIDTH = 300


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
    """Reserves the cell margins, so values are never cut, and draws the bars."""

    def sizeHint(self, option: QStyleOptionViewItem, index: QModelIndex) -> QSize:  # noqa: N802
        return super().sizeHint(option, index) + QSize(CELL_PADDING, 0)

    def paint(self, painter: QPainter, option: QStyleOptionViewItem, index: QModelIndex) -> None:
        super().paint(painter, option, index)
        percent = index.data(PERCENT_ROLE)
        if percent is None:
            return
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
            area.setWidth(max(area.width() * min(percent, 100) / 100, BAR_HEIGHT))
            painter.setBrush(color)
            painter.drawRoundedRect(area, BAR_HEIGHT / 2, BAR_HEIGHT / 2)
        painter.restore()


class RecordTable[T](QTableView):
    """Read-only table that shows one record per row and keeps the selection on refresh."""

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
        self._model.set_records(records)
        if selected is not None:
            self.select(selected.id)
        self.selection_changed.emit()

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


def make_primary(button: QPushButton) -> None:
    """Fill the main button of a dialog, whose box may have given it its look already."""
    button.setProperty("primary", True)
    button.style().unpolish(button)
    button.style().polish(button)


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
        font = QFont()  # The family stays inherited, so it follows the theme.
        font.setPointSizeF(font.pointSizeF() * 1.4)
        font.setBold(True)
        self.title_label.setFont(font)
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
    """Short explanation under the field of a form, as wide as the form."""

    def __init__(self, text: str = "", parent: QWidget | None = None) -> None:
        super().__init__(Tone.MUTED, text, parent)
        policy = QSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        policy.setHeightForWidth(True)
        self.setSizePolicy(policy)

    def sizeHint(self) -> QSize:  # noqa: N802
        # The one of QLabel assumes a narrow column and leaves a gap around short texts.
        width = min(self.fontMetrics().horizontalAdvance(self.text()) + 4, NOTE_WIDTH)
        return QSize(width, self.heightForWidth(width))


class AmountEdit(QLineEdit):
    """Number field with Chilean format; normalizes the text when leaving the field."""

    def __init__(self, parent: QWidget | None = None, *, placeholder: str = "0") -> None:
        super().__init__(parent)
        self.setPlaceholderText(placeholder)
        self.setAlignment(Qt.AlignmentFlag.AlignRight)
        self.editingFinished.connect(self._normalize)

    def value(self) -> Decimal:
        return parse_decimal(self.text())

    def value_or_none(self) -> Decimal | None:
        return self.value() if self.text().strip() else None

    def set_value(self, value: Decimal) -> None:
        self.setText(format_decimal(value))

    def _normalize(self) -> None:
        try:
            self.set_value(self.value())
        except InputError:
            return


class DateEdit(QDateEdit):
    def __init__(self, value: date | None = None, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setCalendarPopup(True)
        self.setDisplayFormat("dd-MM-yyyy")
        self.set_value(value or date.today())

    def value(self) -> date:
        return self.date().toPython()

    def set_value(self, value: date) -> None:
        self.setDate(QDate(value.year, value.month, value.day))


class ChoiceBox(QComboBox):
    """Combo box that maps visible labels to Python values."""

    def __init__(self, choices: Mapping[Any, str], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._values: list[Any] = []
        self.set_choices(choices)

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

    def value(self) -> Any:
        index = self.currentIndex()
        return self._values[index] if 0 <= index < len(self._values) else None

    def set_value(self, value: Any) -> None:
        if value in self._values:
            self.setCurrentIndex(self._values.index(value))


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
        self.setWindowTitle(title)
        self.setMinimumWidth(420)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        add_help_key(self)

        layout = QVBoxLayout(self)
        layout.setSpacing(12)
        self.form = QFormLayout()
        self.form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.ExpandingFieldsGrow)
        layout.addLayout(self.form)
        self.error_label = ToneLabel(Tone.NEGATIVE, parent=self)
        self.error_label.hide()
        layout.addWidget(self.error_label)

        self.buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel, self
        )
        accept_button = self.buttons.button(QDialogButtonBox.StandardButton.Save)
        accept_button.setText(accept_text)
        make_primary(accept_button)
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
        try:
            operation = self.build_operation()
        except EXPECTED_ERRORS as exc:
            self.show_error(error_message(exc))
            return
        self._set_saving(True)
        self._runner.run(operation, self._handle_success, self.handle_failure, owner=self)

    def handle_failure(self, exc: Exception) -> None:
        self._set_saving(False)
        self.show_error(error_message(exc))

    def show_error(self, text: str) -> None:
        self._show_message(text, Tone.NEGATIVE)

    def _show_message(self, text: str, tone: Tone) -> None:
        self.error_label.set_tone(tone)
        self.error_label.setText(text)
        self.error_label.show()
        # Without more height, the new text would cut the fields above.
        needed = self.layout().totalHeightForWidth(self.width())
        if needed > self.height():
            self.resize(self.width(), needed)

    def reject(self) -> None:
        if not self._saving:
            super().reject()

    def _handle_success(self, result: object) -> None:
        self._saving = False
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


def confirm(parent: QWidget, title: str, question: str, accept_text: str) -> bool:
    box = QMessageBox(QMessageBox.Icon.Question, title, question, parent=parent)
    accept = box.addButton(accept_text, QMessageBox.ButtonRole.AcceptRole)
    cancel = box.addButton("Cancelar", QMessageBox.ButtonRole.RejectRole)
    box.setDefaultButton(cancel)
    box.exec()
    return box.clickedButton() is accept


def show_failure(parent: QWidget, exc: Exception) -> None:
    QMessageBox.warning(parent, "No se pudo completar la acción", error_message(exc))
