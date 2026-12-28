from __future__ import annotations

from collections.abc import Callable, Sequence
from datetime import date
from typing import Any

from PySide6.QtWidgets import QCheckBox, QLabel, QLineEdit, QWidget

from money_console.application import AllocationInput, GoalInput, GoalService
from money_console.application.dto import AccountDTO, GoalDTO, LinkableMovementDTO
from money_console.domain.enums import AccountNature, AllocationDirection, CurrencyUnit
from money_console.presentation.formatting import (
    CURRENCY_LABELS,
    MOVEMENT_KIND_LABELS,
    format_date,
)
from money_console.presentation.task_runner import TaskRunner
from money_console.presentation.widgets import AmountEdit, ChoiceBox, DateEdit, FormDialog


class GoalDialog(FormDialog):
    help_topic = "metas"

    def __init__(
        self,
        service: GoalService,
        runner: TaskRunner,
        parent: QWidget,
        accounts: Sequence[AccountDTO],
        goal: GoalDTO | None = None,
        *,
        default_currency: CurrencyUnit = CurrencyUnit.CLP,
    ) -> None:
        super().__init__("Editar meta" if goal else "Nueva meta", runner, parent)
        self._service = service
        self._goal = goal
        self._accounts = {
            account.id: account
            for account in accounts
            if account.nature is AccountNature.ASSET
            and (account.is_active or (goal is not None and account.id == goal.account_id))
        }

        self.name_edit = QLineEdit(self)
        self.name_edit.setMaxLength(120)
        self.account_box = ChoiceBox(
            {None: "Ninguna: la llevo aparte"}
            | {
                account.id: f"{account.name} ({account.currency.value})"
                for account in self._accounts.values()
            },
            self,
        )
        self.hint_label = QLabel(self)
        self.hint_label.setWordWrap(True)
        self.hint_label.setMinimumHeight(self.fontMetrics().lineSpacing() * 2)
        self.currency_box = ChoiceBox(CURRENCY_LABELS, self)
        self.currency_box.set_value(default_currency)
        self.amount_edit = AmountEdit(self)
        self.date_check = QCheckBox("Tiene fecha objetivo", self)
        self.date_edit = DateEdit(goal.target_date if goal else None, self)

        self.form.addRow("Nombre:", self.name_edit)
        self.form.addRow("Cuenta donde ahorras:", self.account_box)
        self.form.addRow("", self.hint_label)
        self.form.addRow("Moneda:", self.currency_box)
        self.form.addRow("Monto objetivo:", self.amount_edit)
        self.form.addRow("", self.date_check)
        self.form.addRow("Fecha objetivo:", self.date_edit)

        if goal is not None:
            self.name_edit.setText(goal.name)
            self.account_box.set_value(goal.account_id)
            self.currency_box.set_value(goal.target.unit)
            self.amount_edit.set_value(goal.target.amount)
            self.date_check.setChecked(goal.target_date is not None)

        self.account_box.currentIndexChanged.connect(self._sync_account)
        self.date_check.toggled.connect(self.date_edit.setEnabled)
        self.date_edit.setEnabled(self.date_check.isChecked())
        self._sync_account()

    def _sync_account(self) -> None:
        account = self._accounts.get(self.account_box.value())
        self.currency_box.setEnabled(account is None)
        if account is None:
            self.hint_label.setText("Anotas aportes y retiros sin vincularlos a una cuenta.")
        else:
            self.currency_box.set_value(account.currency)
            self.hint_label.setText("Cada aporte o retiro se vincula a un movimiento de la cuenta.")

    def build_operation(self) -> Callable[[], Any]:
        data = GoalInput(
            name=self.name_edit.text(),
            target_amount=self.amount_edit.value(),
            currency=self.currency_box.value(),
            target_date=self.date_edit.value() if self.date_check.isChecked() else None,
            account_id=self.account_box.value(),
        )
        if self._goal is None:
            return lambda: self._service.create(data)
        goal_id = self._goal.id
        return lambda: self._service.update(goal_id, data)


def _movement_label(movement: LinkableMovementDTO) -> str:
    label = f"{format_date(movement.occurred_on)} · {MOVEMENT_KIND_LABELS[movement.kind]}"
    if movement.description:
        text = movement.description
        label += f" · {text if len(text) <= 30 else text[:29] + '…'}"
    return f"{label} · {movement.available}"


class AllocationDialog(FormDialog):
    """Registers a contribution or a withdrawal on a goal."""

    help_topic = "metas"

    def __init__(
        self,
        service: GoalService,
        runner: TaskRunner,
        parent: QWidget,
        goal: GoalDTO,
        direction: AllocationDirection,
        movements: Sequence[LinkableMovementDTO] = (),
    ) -> None:
        is_contribution = direction is AllocationDirection.CONTRIBUTION
        super().__init__(
            "Registrar aporte" if is_contribution else "Registrar retiro", runner, parent
        )
        self._service = service
        self._goal = goal
        self._direction = direction
        self._movements = {movement.id: movement for movement in movements}

        self.movement_box = ChoiceBox(
            {movement.id: _movement_label(movement) for movement in movements}, self
        )
        self.date_edit = DateEdit(date.today(), self)
        self.amount_edit = AmountEdit(self)
        self.note_edit = QLineEdit(self)

        self.form.addRow("Meta:", QLabel(f"{goal.name} (ahorrado: {goal.saved})", self))
        self.form.addRow("Movimiento:", self.movement_box)
        self.form.addRow("Fecha:", self.date_edit)
        self.form.addRow(f"Monto en {goal.target.unit.value}:", self.amount_edit)
        self.form.addRow("Nota:", self.note_edit)
        self.form.setRowVisible(self.movement_box, goal.account_id is not None)
        self.form.setRowVisible(self.date_edit, goal.account_id is None)

        if self._movements:
            self.movement_box.currentIndexChanged.connect(self._suggest_amount)
            self._suggest_amount()

    def _suggest_amount(self) -> None:
        self.amount_edit.set_value(self._movements[self.movement_box.value()].available.amount)

    def build_operation(self) -> Callable[[], Any]:
        linked = self._goal.account_id is not None
        data = AllocationInput(
            direction=self._direction,
            amount=self.amount_edit.value(),
            occurred_on=None if linked else self.date_edit.value(),
            movement_id=self.movement_box.value() if linked else None,
            note=self.note_edit.text(),
        )
        goal_id = self._goal.id
        return lambda: self._service.allocate(goal_id, data)
