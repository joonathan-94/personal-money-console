"""Forms of the recurring items, and the strip that shows their next dates at home."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from datetime import date, timedelta
from typing import Any

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QPalette, QResizeEvent
from PySide6.QtWidgets import (
    QCheckBox,
    QDialogButtonBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from money_console.application import ConfirmInput, RecurringInput, RecurringService
from money_console.application.dto import RecurringDTO, RecurringRecordDTO, UpcomingDTO
from money_console.config.settings import AppSettings
from money_console.domain.enums import (
    Frequency,
    MovementDirection,
    MovementKind,
    RecurringKind,
    ResolutionStatus,
)
from money_console.domain.period import business_today
from money_console.presentation.formatting import (
    FREQUENCY_LABELS,
    MONTH_NAMES,
    RECURRING_KIND_LABELS,
    WEEKDAY_NAMES,
    InputError,
    format_date,
    format_days_left,
    format_signed,
)
from money_console.presentation.movement_dialog import MovementLookups
from money_console.presentation.palettes import Tone
from money_console.presentation.task_runner import TaskRunner
from money_console.presentation.theme import ToneLabel, text_scale
from money_console.presentation.widgets import (
    AmountEdit,
    ChoiceBox,
    Column,
    DateEdit,
    FormDialog,
    Note,
    RecordTable,
)

SHOWN_DATES = 3


def account_text(record: RecurringDTO | UpcomingDTO) -> str:
    if record.to_account_name is None:
        return record.account_name
    return f"{record.account_name} → {record.to_account_name}"


def amount_text(record: RecurringDTO | UpcomingDTO) -> str:
    """Show the sign of what enters or leaves; a transfer only changes place."""
    if record.kind is RecurringKind.TRANSFER:
        return str(record.amount)
    is_income = record.kind is RecurringKind.INCOME
    return format_signed(
        record.amount, MovementDirection.INFLOW if is_income else MovementDirection.OUTFLOW
    )


def late_tone(entry: UpcomingDTO) -> Tone | None:
    return Tone.WARNING if entry.is_late else None


def _describe_repetition(frequency: Frequency, day: date) -> str:
    if frequency is Frequency.WEEKLY:
        return f"Todas las semanas, el {WEEKDAY_NAMES[day.weekday()]}."
    if frequency is Frequency.YEARLY:
        return f"Todos los años, el {day.day} de {MONTH_NAMES[day.month - 1]}."
    if day.day <= 28:
        return f"Todos los meses, el día {day.day}."
    return f"Todos los meses, el día {day.day}, o el último si el mes es más corto."


class RecurringDialog(FormDialog):
    help_topic = "recurrentes"

    def __init__(
        self,
        service: RecurringService,
        runner: TaskRunner,
        parent: QWidget,
        lookups: MovementLookups,
        settings: AppSettings,
        item: RecurringDTO | None = None,
    ) -> None:
        super().__init__("Editar recurrente" if item else "Nuevo recurrente", runner, parent)
        self._service = service
        self._lookups = lookups
        self._item = item

        self.name_edit = QLineEdit(self)
        self.name_edit.setMaxLength(120)
        self.name_edit.setPlaceholderText("Arriendo, sueldo, internet…")
        kinds = dict(RECURRING_KIND_LABELS)
        if len(self._accounts(RecurringKind.TRANSFER)) < 2:
            del kinds[RecurringKind.TRANSFER]
        self.kind_box = ChoiceBox(kinds, self)
        self.amount_edit = AmountEdit(self)
        self.category_box = ChoiceBox(
            {None: "Selecciona una categoría"}
            | lookups.active_categories(item.category_id if item else None),
            self,
        )
        self.account_label = QLabel(self)
        self.account_box = ChoiceBox({}, self)
        self.to_account_box = ChoiceBox({}, self)
        self.frequency_box = ChoiceBox(FREQUENCY_LABELS, self)
        self.frequency_box.set_value(Frequency.MONTHLY)
        self.next_edit = DateEdit(business_today(), self)
        self.hint_label = Note(parent=self, lines=2)
        self.end_check = QCheckBox("Tiene fecha de término", self)
        # Starting today would leave a single date.
        self.end_edit = DateEdit(business_today() + timedelta(days=365), self)

        self.form.addRow("Nombre:", self.name_edit)
        self.form.addRow("Tipo:", self.kind_box)
        self.form.addRow("Monto:", self.amount_edit)
        self.form.addRow("Categoría:", self.category_box)
        self.form.addRow(self.account_label, self.account_box)
        self.form.addRow("Hacia:", self.to_account_box)
        self.form.addRow("Se repite:", self.frequency_box)
        self.form.addRow("Próxima fecha:", self.next_edit)
        self.form.addRow("", self.hint_label)
        self.form.addRow("", self.end_check)
        self.form.addRow("Termina:", self.end_edit)

        if item is not None:
            self.kind_box.set_value(item.kind)
        self._sync_kind()
        if item is None:
            self.account_box.set_value(lookups.default_account_id(MovementKind.EXPENSE, settings))
        else:
            self._fill(item)
        self._avoid_same_account()

        self.kind_box.currentIndexChanged.connect(self._sync_kind)
        self.account_box.currentIndexChanged.connect(self._avoid_same_account)
        self.frequency_box.currentIndexChanged.connect(self._explain_repetition)
        self.next_edit.dateChanged.connect(self._explain_repetition)
        self.end_check.toggled.connect(self.end_edit.setEnabled)
        self.end_edit.setEnabled(self.end_check.isChecked())
        self._explain_repetition()

    def _fill(self, item: RecurringDTO) -> None:
        self.name_edit.setText(item.name)
        self.amount_edit.set_value(item.amount.amount)
        self.category_box.set_value(item.category_id)
        self.account_box.set_value(item.account_id)
        self.to_account_box.set_value(item.to_account_id)
        self.frequency_box.set_value(item.frequency)
        if item.next_on is not None:
            self.next_edit.set_value(item.next_on)
        if item.ends_on is not None:
            self.end_check.setChecked(True)
            self.end_edit.set_value(item.ends_on)

    def _accounts(self, kind: RecurringKind, current_id: int | None = None) -> dict[int, str]:
        is_income = kind is RecurringKind.INCOME
        return self._lookups.accounts_for(
            MovementKind.INCOME if is_income else MovementKind.EXPENSE, current_id
        )

    def _sync_kind(self) -> None:
        kind, item = self.kind_box.value(), self._item
        is_transfer = kind is RecurringKind.TRANSFER
        self.account_box.set_choices(self._accounts(kind, item.account_id if item else None))
        self.to_account_box.set_choices(self._accounts(kind, item.to_account_id if item else None))
        self.account_label.setText("Desde:" if is_transfer else "Cuenta:")
        self.form.setRowVisible(self.category_box, kind is RecurringKind.EXPENSE)
        self.form.setRowVisible(self.to_account_box, is_transfer)
        self._avoid_same_account()

    def _avoid_same_account(self) -> None:
        source = self.account_box.value()
        if self.to_account_box.value() == source:
            others = (i for i in self._accounts(RecurringKind.TRANSFER) if i != source)
            self.to_account_box.set_value(next(others, None))

    def _explain_repetition(self) -> None:
        self.hint_label.setText(
            _describe_repetition(self.frequency_box.value(), self.next_edit.value())
        )

    def build_operation(self) -> Callable[[], Any]:
        kind = self.kind_box.value()
        amount = self.amount_edit.value()
        category_id = self.category_box.value() if kind is RecurringKind.EXPENSE else None
        if kind is RecurringKind.EXPENSE and category_id is None:
            raise InputError("Selecciona una categoría para el gasto.", self.category_box)
        data = RecurringInput(
            name=self.name_edit.text(),
            kind=kind,
            amount=amount,
            account_id=self.account_box.value(),
            frequency=self.frequency_box.value(),
            next_on=self.next_edit.value(),
            ends_on=self.end_edit.value() if self.end_check.isChecked() else None,
            to_account_id=(self.to_account_box.value() if kind is RecurringKind.TRANSFER else None),
            category_id=category_id,
        )
        if self._item is None:
            return lambda: self._service.create(data)
        item_id = self._item.id
        return lambda: self._service.update(item_id, data)


class ConfirmDateDialog(FormDialog):
    """Registers one date with what was expected, unless the user corrects it."""

    help_topic = "recurrentes"

    def __init__(
        self,
        service: RecurringService,
        runner: TaskRunner,
        parent: QWidget,
        entry: UpcomingDTO,
        settings: AppSettings,
    ) -> None:
        kind = RECURRING_KIND_LABELS[entry.kind]
        super().__init__(f"Registrar {kind.lower()}", runner, parent, accept_text="Registrar")
        self._service = service
        self._entry = entry
        self._looks_for_mistakes = settings.ui.suggestions
        is_transfer = entry.kind is RecurringKind.TRANSFER
        self.done_text = f"{kind} {'registrada' if is_transfer else 'registrado'}"

        self.amount_edit = AmountEdit(self)
        self.amount_edit.set_value(entry.amount.amount)
        # A payment made in advance happens today; a late one, when it was due.
        self.date_edit = DateEdit(min(entry.due_on, business_today()), self)
        details = (account_text(entry), entry.category_name)
        self.form.addRow("Recurrente:", QLabel(entry.name, self))
        self.form.addRow("", Note(" · ".join(filter(None, details)), self))
        self.form.addRow("Correspondía al:", QLabel(format_date(entry.due_on), self))
        self.form.addRow(f"Monto en {entry.amount.unit.value}:", self.amount_edit)
        self.form.addRow("Fecha:", self.date_edit)
        self.ask_again_after(self.amount_edit.textChanged, self.date_edit.dateChanged)

    def build_operation(self) -> Callable[[], Any]:
        entry = self._entry
        data = ConfirmInput(self.amount_edit.value(), self.date_edit.value())
        ask = self._looks_for_mistakes and not self.is_confirmed
        return lambda: self._service.confirm(entry.item_id, entry.due_on, data, ask=ask)


def _record_status(record: RecurringRecordDTO) -> str:
    if record.status is ResolutionStatus.SKIPPED:
        return "Omitida"
    return "Registrada, pero la eliminaste" if record.is_deleted else "Registrada"


class AnsweredDatesDialog(FormDialog):
    """Dates already answered, which can go back to the list of the ones to confirm."""

    help_topic = "recurrentes"

    def __init__(
        self,
        service: RecurringService,
        runner: TaskRunner,
        parent: QWidget,
        item: RecurringDTO,
        records: Sequence[RecurringRecordDTO],
    ) -> None:
        super().__init__(
            f"Fechas respondidas de «{item.name}»", runner, parent, accept_text="Volver a proponer"
        )
        self._service = service
        self._item_id = item.id
        self.table: RecordTable[RecurringRecordDTO] = RecordTable(
            (
                Column("Fecha", lambda r: format_date(r.due_on)),
                Column("Estado", _record_status),
                Column("Monto", lambda r: str(r.amount or "—"), numeric=True),
            ),
            stretch=1,
            is_muted=lambda record: record.can_reopen,
            empty_text="Aquí verás las fechas que registres u omitas.",
            parent=self,
        )
        self.table.setMinimumHeight(220)
        self.table.set_records(records)
        self.layout().insertWidget(0, self.table, 1)
        self.buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("Cerrar")
        self.table.selection_changed.connect(self._sync_button)
        self._sync_button()

    def _sync_button(self) -> None:
        self.accept_button.setEnabled(self.table.selected() is not None)

    def build_operation(self) -> Callable[[], Any]:
        due_on = self.table.selected().due_on
        return lambda: self._service.reopen(self._item_id, due_on)


class _UpcomingButton(QPushButton):
    """A date to confirm: when and how much above, and what it is below."""

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.entry: UpcomingDTO | None = None
        self.when_label = ToneLabel(parent=self)
        self.when_label.setWordWrap(False)
        self.name_label = QLabel(self)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 5, 10, 5)
        layout.setSpacing(1)
        # Inside a button, a label takes the color of the button and would ignore its tone.
        self.when_label.setForegroundRole(QPalette.ColorRole.WindowText)
        for label in (self.name_label, self.when_label):
            label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
            layout.addWidget(label)
        # The width comes from the strip, never from a long name.
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)

    def show_entry(self, entry: UpcomingDTO) -> None:
        self.entry = entry
        when = format_days_left(entry.days_left)
        self.when_label.setText(f"{when} · {amount_text(entry)}")
        self.when_label.set_tone(late_tone(entry) or Tone.MUTED)
        text = f"{entry.name}, {format_date(entry.due_on)}, {account_text(entry)}"
        self.setToolTip(f"{text}. Pulsa para registrarlo.")
        self.setAccessibleName(f"{entry.name}, {self.when_label.text()}")
        self._fit_name()

    def sizeHint(self) -> QSize:  # noqa: N802
        return self.layout().sizeHint()

    def minimumSizeHint(self) -> QSize:  # noqa: N802
        return QSize(self.when_label.sizeHint().width() + 20, self.sizeHint().height())

    def resizeEvent(self, event: QResizeEvent) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._fit_name()

    def _fit_name(self) -> None:
        if self.entry is not None:
            self.name_label.setText(
                self.name_label.fontMetrics().elidedText(
                    self.entry.name, Qt.TextElideMode.ElideRight, max(self.width() - 22, 0)
                )
            )


class UpcomingStrip(QFrame):
    """The next dates to confirm in one row. Without any, it takes no space at all."""

    chosen = Signal(object)

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.setObjectName("card")
        self.title_label = QLabel("Próximos pagos", self)
        self.count_label = ToneLabel(parent=self)
        self.count_label.setWordWrap(False)
        titles = QVBoxLayout()
        titles.setSpacing(1)
        titles.addWidget(self.title_label)
        titles.addWidget(self.count_label)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(12, 8, 8, 8)
        layout.setSpacing(8)
        layout.addLayout(titles)
        self.date_buttons = [_UpcomingButton(self) for _ in range(SHOWN_DATES)]
        for button in self.date_buttons:
            button.clicked.connect(lambda _checked=False, b=button: self.chosen.emit(b.entry))
            layout.addWidget(button, 1)
        self.all_button = QPushButton("Ver todos", self)
        layout.addWidget(self.all_button)

    def show_entries(self, entries: Sequence[UpcomingDTO]) -> None:
        self.setVisible(bool(entries))
        late = sum(entry.is_late for entry in entries)
        delayed = f"{late} {'atrasado' if late == 1 else 'atrasados'}"
        self.count_label.setText(delayed if late else f"{len(entries)} en 30 días")
        self.count_label.set_tone(Tone.WARNING if late else Tone.MUTED)
        room = SHOWN_DATES if text_scale() == 1 else SHOWN_DATES - 1  # Never cut an amount.
        entries = entries[:room]
        for number, button in enumerate(self.date_buttons):
            button.setVisible(number < len(entries))
            if number < len(entries):
                button.show_entry(entries[number])
