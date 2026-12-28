"""Reusable widgets shared by pages and dialogs."""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Any

from PySide6.QtCore import QAbstractTableModel, QDate, QModelIndex, QSize, Qt, Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QDateEdit,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QHeaderView,
    QLineEdit,
    QMessageBox,
    QStyledItemDelegate,
    QStyleOptionViewItem,
    QTableView,
    QVBoxLayout,
    QWidget,
)

from money_console.presentation.errors import EXPECTED_ERRORS, error_message
from money_console.presentation.formatting import InputError, format_decimal, parse_decimal
from money_console.presentation.task_runner import TaskRunner
from money_console.presentation.theme import Tone, ToneLabel, tone_color

CELL_PADDING = 24


@dataclass(frozen=True, slots=True)
class Column[T]:
    title: str
    text: Callable[[T], str]
    numeric: bool = False
    color: Callable[[T], Tone | None] | None = None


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


class _PaddedDelegate(QStyledItemDelegate):
    """Reserve the cell margins the Windows style omits, so values are never cut."""

    def sizeHint(self, option: QStyleOptionViewItem, index: QModelIndex) -> QSize:  # noqa: N802
        return super().sizeHint(option, index) + QSize(CELL_PADDING, 0)


class RecordTable[T](QTableView):
    """Read-only table that shows one record per row and keeps the selection on refresh."""

    selection_changed = Signal()

    def __init__(
        self,
        columns: Sequence[Column[T]],
        *,
        stretch: int,
        is_muted: Callable[[T], bool] = lambda _record: False,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._model = RecordTableModel(columns, is_muted, self)
        self.setModel(self._model)
        self.setItemDelegate(_PaddedDelegate(self))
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
        header.setSectionResizeMode(stretch, QHeaderView.ResizeMode.Stretch)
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

    completed = Signal(object)

    def __init__(
        self, title: str, runner: TaskRunner, parent: QWidget, *, accept_text: str = "Guardar"
    ) -> None:
        super().__init__(parent)
        self._runner = runner
        self._saving = False
        self.setWindowTitle(title)
        self.setMinimumWidth(420)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)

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
        self.buttons.button(QDialogButtonBox.StandardButton.Save).setText(accept_text)
        self.buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("Cancelar")
        self.buttons.accepted.connect(self.submit)
        self.buttons.rejected.connect(self.reject)
        layout.addWidget(self.buttons)

    def build_operation(self) -> Callable[[], Any]:
        """Read the widgets and return the use case call to run outside the UI thread."""
        raise NotImplementedError

    def submit(self) -> None:
        if self._saving:
            return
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
