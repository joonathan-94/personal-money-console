from __future__ import annotations

from collections.abc import Callable
from typing import Any

from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QWidget

from money_console.application.dto import (
    RecurringDTO,
    RecurringPageDTO,
    RecurringRecordDTO,
    UpcomingDTO,
)
from money_console.bootstrap import AppContext
from money_console.domain.enums import MovementKind
from money_console.presentation.formatting import (
    FREQUENCY_LABELS,
    RECURRING_KIND_LABELS,
    format_date,
    format_days_left,
)
from money_console.presentation.movement_dialog import MovementLookups
from money_console.presentation.pages import Page
from money_console.presentation.recurring_dialogs import (
    AnsweredDatesDialog,
    ConfirmDateDialog,
    RecurringDialog,
    account_text,
    amount_text,
    late_tone,
)
from money_console.presentation.task_runner import TaskRunner
from money_console.presentation.widgets import (
    Column,
    EmptyState,
    PrimaryButton,
    RecordTable,
    confirm,
)


def _next_text(item: RecurringDTO) -> str:
    if not item.is_active:
        return "En pausa"
    return format_date(item.next_on) if item.next_on else "Terminado"


class RecurringPage(Page):
    title = "Recurrentes"
    help_topic = "recurrentes"
    history_types = ("RecurringItem", "RecurringDate")

    def __init__(self, context: AppContext, runner: TaskRunner, parent: QWidget) -> None:
        super().__init__(context, runner, parent)
        toolbar = QHBoxLayout()
        self.new_button = PrimaryButton("Nuevo recurrente", self)
        self.edit_button = QPushButton("Editar", self)
        self.toggle_button = QPushButton("Pausar", self)
        self.dates_button = QPushButton("Fechas respondidas", self)
        self.delete_button = QPushButton("Eliminar", self)
        for button in (
            self.new_button,
            self.edit_button,
            self.toggle_button,
            self.dates_button,
            self.delete_button,
        ):
            toolbar.addWidget(button)
        toolbar.addStretch()
        self.page_layout.addLayout(toolbar)

        self.table: RecordTable[RecurringDTO] = RecordTable(
            (
                Column("Nombre", lambda i: i.name),
                Column("Tipo", lambda i: RECURRING_KIND_LABELS[i.kind]),
                Column("Cuenta", account_text),
                Column("Se repite", lambda i: FREQUENCY_LABELS[i.frequency]),
                Column("Próxima fecha", _next_text),
                Column("Monto", amount_text, numeric=True),
            ),
            stretch=(0, 2),
            is_muted=lambda item: not item.is_active or item.next_on is None,
            parent=self,
        )
        self.page_layout.addWidget(self.table, 1)
        self.empty_state = EmptyState(
            "Guarda aquí lo que se repite: el sueldo, el arriendo, las suscripciones o tu "
            "ahorro del mes. En su fecha, la aplicación te lo propone y tú decides.",
            self,
            ("Nuevo recurrente", lambda: self._open_editor(None)),
        )
        self.empty_state.hide()
        self.page_layout.addWidget(self.empty_state, 1)

        actions = QHBoxLayout()
        self.upcoming_label = QLabel("Próximos pagos: atrasados y de los siguientes 30 días", self)
        self.confirm_button = QPushButton("Confirmar", self)
        self.skip_button = QPushButton("Omitir", self)
        actions.addWidget(self.upcoming_label, 1)
        actions.addWidget(self.confirm_button)
        actions.addWidget(self.skip_button)
        self.page_layout.addLayout(actions)
        self.upcoming_table: RecordTable[UpcomingDTO] = RecordTable(
            (
                Column("Fecha", lambda u: format_date(u.due_on)),
                Column("Cuándo", lambda u: format_days_left(u.days_left), color=late_tone),
                Column("Nombre", lambda u: u.name),
                Column("Cuenta", account_text),
                Column("Monto", amount_text, numeric=True),
            ),
            stretch=(2, 3),
            empty_text="No hay nada por confirmar en los próximos 30 días.",
            parent=self,
        )
        self.page_layout.addWidget(self.upcoming_table, 1)

        self.new_button.clicked.connect(lambda: self._open_editor(None))
        self.edit_button.clicked.connect(self._edit_selected)
        self.toggle_button.clicked.connect(self._toggle_selected)
        self.dates_button.clicked.connect(self._show_dates)
        self.delete_button.clicked.connect(self._delete_selected)
        self.confirm_button.clicked.connect(self._confirm_selected)
        self.skip_button.clicked.connect(self._skip_selected)
        self.table.doubleClicked.connect(self._edit_selected)
        self.table.set_actions(
            self.edit_button, self.toggle_button, self.dates_button, delete=self.delete_button
        )
        self.table.selection_changed.connect(self._sync_buttons)
        self.upcoming_table.doubleClicked.connect(self._confirm_selected)
        self.upcoming_table.set_actions(self.confirm_button, self.skip_button)
        self.table.set_history(lambda r: self.history_requested.emit("RecurringItem", r.id))
        self.upcoming_table.selection_changed.connect(self._sync_buttons)
        self._sync_buttons()

    def reload(self) -> None:
        self.load(self.services.recurring.get_page, self._show_page)

    def _show_page(self, page: RecurringPageDTO) -> None:
        self.table.set_records(page.items)
        self.upcoming_table.set_records(page.upcoming)
        self.empty_state.setVisible(not page.items)
        self.table.setVisible(bool(page.items))
        # A card may wait for its payment although nothing repeats.
        for widget in (
            self.upcoming_label,
            self.confirm_button,
            self.skip_button,
            self.upcoming_table,
        ):
            widget.setVisible(bool(page.items or page.upcoming))

    def _sync_buttons(self) -> None:
        item, entry = self.table.selected(), self.upcoming_table.selected()
        for button in (
            self.edit_button,
            self.toggle_button,
            self.dates_button,
            self.delete_button,
        ):
            button.setEnabled(item is not None)
        is_paused = item is not None and not item.is_active
        self.toggle_button.setText("Reanudar" if is_paused else "Pausar")
        self.confirm_button.setEnabled(entry is not None)
        # What a card asks for has to be paid; it cannot be skipped.
        is_card = entry is not None and entry.card_id is not None
        self.confirm_button.setText("Pagar" if is_card else "Confirmar")
        self.skip_button.setEnabled(entry is not None and not is_card)

    def _edit_selected(self) -> None:
        item = self.table.selected()
        if item is not None:
            self._open_editor(item)

    def _open_editor(self, item: RecurringDTO | None) -> None:
        services = self.services

        def open_dialog(lookups: MovementLookups) -> None:
            if item is None and not lookups.accounts_for(MovementKind.EXPENSE):
                self.explain_missing("una cuenta activa", "Cuentas")
                return
            dialog = RecurringDialog(
                services.recurring, self._runner, self, lookups, self._context.settings, item
            )
            self.open_form(dialog, "Recurrente guardado")

        self.run(lambda: MovementLookups.load(services), open_dialog)

    def _toggle_selected(self) -> None:
        item, recurring = self.table.selected(), self.services.recurring
        if item is None:
            return
        if item.is_active:
            self._change(lambda: recurring.pause(item.id), f"«{item.name}» en pausa")
        else:
            self._change(lambda: recurring.resume(item.id), f"«{item.name}» reanudado")

    def _show_dates(self) -> None:
        item, recurring = self.table.selected(), self.services.recurring
        if item is None:
            return

        def open_dialog(records: tuple[RecurringRecordDTO, ...]) -> None:
            dialog = AnsweredDatesDialog(recurring, self._runner, self, item, records)
            self.open_form(dialog, "La fecha vuelve a estar por confirmar")

        self.run(lambda: recurring.list_records(item.id), open_dialog)

    def _delete_selected(self) -> None:
        item = self.table.selected()
        if item is not None and confirm(
            self,
            "Eliminar recurrente",
            f"¿Eliminar «{item.name}»?\n\nDejará de proponerse y perderás sus fechas "
            "respondidas. Los movimientos que ya registraste no cambian.",
            "Eliminar",
            danger=True,
        ):
            self._change(
                lambda: self.services.recurring.delete(item.id), f"«{item.name}» eliminado"
            )

    def _confirm_selected(self) -> None:
        entry = self.upcoming_table.selected()
        if entry is not None and entry.card_id is not None:
            self.pay_card(entry.card_id, entry.amount)
        elif entry is not None:
            dialog = ConfirmDateDialog(
                self.services.recurring, self._runner, self, entry, self._context.settings
            )
            self.open_form(dialog, dialog.done_text)

    def _skip_selected(self) -> None:
        entry = self.upcoming_table.selected()
        if entry is not None:
            self._change(
                lambda: self.services.recurring.skip(entry.item_id, entry.due_on),
                "Fecha omitida. Puedes recuperarla en Fechas respondidas",
            )

    def _change(self, operation: Callable[[], Any], message: str) -> None:
        def finish(_result: object) -> None:
            self.notified.emit(message)
            self.reload()

        self.run(operation, finish)
