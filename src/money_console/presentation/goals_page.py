from __future__ import annotations

from collections.abc import Callable
from typing import Any

from PySide6.QtWidgets import (
    QCheckBox,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QWidget,
)

from money_console.application.dto import AccountDTO, AllocationDTO, GoalDTO, LinkableMovementDTO
from money_console.bootstrap import AppContext
from money_console.domain.enums import AllocationDirection, CurrencyUnit, GoalStatus
from money_console.presentation.formatting import format_date, format_percent, format_signed
from money_console.presentation.goal_dialogs import AllocationDialog, GoalDialog
from money_console.presentation.pages import Page
from money_console.presentation.palettes import Tone
from money_console.presentation.task_runner import TaskRunner
from money_console.presentation.theme import ToneLabel
from money_console.presentation.widgets import (
    Column,
    EmptyState,
    PrimaryButton,
    RecordTable,
    confirm,
)

GOAL_STATUS_LABELS = {
    GoalStatus.ACTIVE: "En curso",
    GoalStatus.ACHIEVED: "Cumplida",
    GoalStatus.CLOSED: "Cerrada",
    GoalStatus.ARCHIVED: "Archivada",
}
ALLOCATION_LABELS = {
    AllocationDirection.CONTRIBUTION: "Aporte",
    AllocationDirection.WITHDRAWAL: "Retiro",
}


class GoalsPage(Page):
    title = "Metas"
    help_topic = "metas"
    history_types = ("SavingsGoal", "GoalAllocation")

    def __init__(self, context: AppContext, runner: TaskRunner, parent: QWidget) -> None:
        super().__init__(context, runner, parent)
        toolbar = QHBoxLayout()
        toolbar.setSpacing(11)  # The widest one: with more, the whole window would need to grow.
        self.new_button = PrimaryButton("Nueva meta", self)
        self.contribute_button = QPushButton("Aportar", self)
        self.withdraw_button = QPushButton("Retirar", self)
        self.edit_button = QPushButton("Editar", self)
        self.close_button = QPushButton("Cerrar", self)
        self.archive_button = QPushButton("Archivar", self)
        self.reopen_button = QPushButton("Reabrir", self)
        self.finished_check = QCheckBox("Mostrar cerradas y archivadas", self)
        for button in (
            self.new_button,
            self.contribute_button,
            self.withdraw_button,
            self.edit_button,
            self.close_button,
            self.archive_button,
            self.reopen_button,
        ):
            toolbar.addWidget(button)
        toolbar.addStretch()
        toolbar.addWidget(self.finished_check)
        self.page_layout.addLayout(toolbar)

        self.table: RecordTable[GoalDTO] = RecordTable(
            (
                Column("Meta", lambda g: g.name),
                Column("Cuenta", lambda g: g.account_name or "Sin cuenta"),
                Column("Objetivo", lambda g: str(g.target), numeric=True),
                Column("Ahorrado", lambda g: str(g.saved), numeric=True),
                Column("Falta", lambda g: str(g.remaining), numeric=True),
                Column(
                    "Avance",
                    lambda g: format_percent(g.percent),
                    numeric=True,
                    percent=lambda g: g.percent,
                ),
                Column(
                    "Fecha objetivo", lambda g: format_date(g.target_date) if g.target_date else "—"
                ),
                Column(
                    "Estado",
                    lambda g: GOAL_STATUS_LABELS[g.status],
                    color=lambda g: Tone.POSITIVE if g.status is GoalStatus.ACHIEVED else None,
                ),
            ),
            stretch=0,
            is_muted=lambda goal: not goal.is_open,
            parent=self,
        )
        self.page_layout.addWidget(self.table, 3)
        self.empty_state = EmptyState(
            "Ahorra para algo concreto: un viaje, un fondo de emergencia o lo que quieras "
            "lograr. Puedes asociar la meta a una cuenta o llevarla aparte.",
            self,
            ("Nueva meta", lambda: self._open_editor(None)),
        )
        self.empty_state.hide()
        self.page_layout.addWidget(self.empty_state, 1)

        self.warning_label = ToneLabel(Tone.WARNING, parent=self)
        self.warning_label.hide()
        self.page_layout.addWidget(self.warning_label)

        history = QHBoxLayout()
        self.history_label = QLabel(self)
        self.remove_button = QPushButton("Quitar aporte o retiro", self)
        history.addWidget(self.history_label, 1)
        history.addWidget(self.remove_button)
        self.page_layout.addLayout(history)
        self.history_table: RecordTable[AllocationDTO] = RecordTable(
            (
                Column("Fecha", lambda a: format_date(a.occurred_on)),
                Column("Tipo", lambda a: ALLOCATION_LABELS[a.direction]),
                Column("Nota", lambda a: a.note or "—"),
                Column(
                    "Monto",
                    lambda a: format_signed(a.amount, a.direction.movement_direction),
                    numeric=True,
                    color=lambda a: (
                        Tone.POSITIVE
                        if a.direction is AllocationDirection.CONTRIBUTION
                        else Tone.NEGATIVE
                    ),
                ),
            ),
            stretch=2,
            parent=self,
        )
        self.page_layout.addWidget(self.history_table, 2)

        self.new_button.clicked.connect(lambda: self._open_editor(None))
        self.contribute_button.clicked.connect(
            lambda: self._allocate(AllocationDirection.CONTRIBUTION)
        )
        self.withdraw_button.clicked.connect(lambda: self._allocate(AllocationDirection.WITHDRAWAL))
        self.edit_button.clicked.connect(self._edit_selected)
        self.close_button.clicked.connect(self._close_selected)
        self.archive_button.clicked.connect(self._archive_selected)
        self.reopen_button.clicked.connect(self._reopen_selected)
        self.remove_button.clicked.connect(self._remove_allocation)
        self.finished_check.toggled.connect(self.reload)
        self.table.doubleClicked.connect(self._edit_selected)
        self.table.set_actions(
            self.edit_button,
            self.contribute_button,
            self.withdraw_button,
            self.close_button,
            self.archive_button,
            self.reopen_button,
        )
        self.history_table.set_actions(delete=self.remove_button)
        self.table.set_history(lambda g: self.history_requested.emit("SavingsGoal", g.id))
        self.table.selection_changed.connect(self._show_selected)
        self.history_table.selection_changed.connect(self._sync_remove_button)
        self._show_selected()

    def reload(self) -> None:
        service, include_finished = self.services.goals, self.finished_check.isChecked()
        self.load(lambda: service.list_all(include_finished=include_finished), self._show_goals)

    def _show_goals(self, goals: tuple[GoalDTO, ...]) -> None:
        self.table.set_records(goals)
        self.empty_state.setVisible(not goals)
        for widget in (self.table, self.history_label, self.history_table, self.remove_button):
            widget.setVisible(bool(goals))
        accounts = sorted({goal.account_name for goal in goals if goal.lacks_funds})
        self.warning_label.setText(
            f"El saldo de {', '.join(accounts)} no alcanza para cubrir lo ahorrado en sus metas. "
            "Si usaste ese dinero, registra el retiro en la meta."
        )
        self.warning_label.setVisible(bool(accounts))

    def _show_selected(self) -> None:
        goal = self.table.selected()
        is_open = goal is not None and goal.is_open
        for button in (
            self.contribute_button,
            self.withdraw_button,
            self.edit_button,
            self.close_button,
        ):
            button.setEnabled(is_open)
        self.archive_button.setEnabled(goal is not None and goal.status is not GoalStatus.ARCHIVED)
        self.reopen_button.setEnabled(goal is not None and not goal.is_open)
        self.history_label.setText(
            f"Aportes y retiros de «{goal.name}»"
            if goal
            else "Selecciona una meta para ver sus aportes y retiros."
        )
        self.history_table.set_records(goal.allocations if goal else ())
        self._sync_remove_button()

    def _sync_remove_button(self) -> None:
        goal = self.table.selected()
        self.remove_button.setEnabled(
            goal is not None and goal.is_open and self.history_table.selected() is not None
        )

    def _edit_selected(self) -> None:
        goal = self.table.selected()
        if goal is not None and goal.is_open:
            self._open_editor(goal)

    def _open_editor(self, goal: GoalDTO | None) -> None:
        services = self.services

        def open_dialog(accounts: tuple[AccountDTO, ...]) -> None:
            currency = CurrencyUnit(self._context.settings.general.base_currency)
            dialog = GoalDialog(
                services.goals, self._runner, self, accounts, goal, default_currency=currency
            )
            self.open_form(dialog, "Meta guardada")

        self.run(services.accounts.list_all, open_dialog)

    def _allocate(self, direction: AllocationDirection) -> None:
        goal, service = self.table.selected(), self.services.goals
        if goal is None:
            return

        def open_dialog(movements: tuple[LinkableMovementDTO, ...]) -> None:
            if goal.account_id is not None and not movements:
                self._explain_no_movements(goal, direction)
                return
            dialog = AllocationDialog(service, self._runner, self, goal, direction, movements)
            self.open_form(dialog, f"{ALLOCATION_LABELS[direction]} registrado")

        self.run(lambda: service.list_linkable_movements(goal.id, direction), open_dialog)

    def _explain_no_movements(self, goal: GoalDTO, direction: AllocationDirection) -> None:
        action = (
            "la transferencia o el ingreso que llevó dinero a"
            if direction is AllocationDirection.CONTRIBUTION
            else "la transferencia o el gasto que sacó dinero de"
        )
        QMessageBox.information(
            self,
            "Falta un movimiento",
            f"No hay movimientos sin asignar en «{goal.account_name}».\n\n"
            f"Primero registra en Movimientos {action} esa cuenta y luego vuelve aquí.",
        )

    def _close_selected(self) -> None:
        goal = self.table.selected()
        if goal is not None and confirm(
            self,
            "Cerrar meta",
            f"¿Cerrar «{goal.name}»?\n\nConservará su historial, pero no aceptará más aportes "
            "ni retiros. Podrás reabrirla.",
            "Cerrar meta",
        ):
            self._change(lambda: self.services.goals.close(goal.id), "Meta cerrada")

    def _archive_selected(self) -> None:
        goal = self.table.selected()
        if goal is not None and confirm(
            self,
            "Archivar meta",
            f"¿Archivar «{goal.name}»?\n\nDejará de verse en la lista, pero conservará su "
            "historial. Podrás reabrirla.",
            "Archivar",
        ):
            self._change(lambda: self.services.goals.archive(goal.id), "Meta archivada")

    def _reopen_selected(self) -> None:
        goal = self.table.selected()
        if goal is not None:
            self._change(lambda: self.services.goals.reopen(goal.id), "Meta reabierta")

    def _remove_allocation(self) -> None:
        allocation = self.history_table.selected()
        if allocation is None:
            return
        label = ALLOCATION_LABELS[allocation.direction].lower()
        if confirm(
            self,
            "Quitar",
            f"¿Quitar este {label} de {allocation.amount}?\n\n"
            "Solo cambia el avance de la meta: tus movimientos y saldos siguen igual.",
            "Quitar",
        ):
            self._change(
                lambda: self.services.goals.remove_allocation(allocation.id),
                f"{label.capitalize()} quitado",
            )

    def _change(self, operation: Callable[[], Any], message: str) -> None:
        def finish(_result: object) -> None:
            self.notified.emit(message)
            self.reload()

        self.run(operation, finish)
