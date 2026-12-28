from __future__ import annotations

from collections.abc import Callable
from datetime import date
from decimal import Decimal
from typing import Any

from PySide6.QtWidgets import QCheckBox, QLineEdit, QWidget

from money_console.application import AccountInput
from money_console.bootstrap import AppContext
from money_console.config.settings import save_preferences
from money_console.domain.enums import AccountType, CurrencyUnit
from money_console.presentation.formatting import ACCOUNT_TYPE_LABELS, CURRENCY_LABELS
from money_console.presentation.task_runner import TaskRunner
from money_console.presentation.widgets import AmountEdit, ChoiceBox, FormDialog, Note

FIRST_ACCOUNT_NAMES = {
    AccountType.CHECKING: "Cuenta vista",
    AccountType.CASH: "Efectivo",
    AccountType.SAVINGS: "Ahorro",
}


class StartDialog(FormDialog):
    """First steps: currency, first account and suggested categories in one form."""

    help_topic = "primeros-pasos"

    def __init__(self, context: AppContext, runner: TaskRunner, parent: QWidget) -> None:
        super().__init__("Primeros pasos", runner, parent, accept_text="Empezar")
        self._context = context
        self.currency_box = ChoiceBox(CURRENCY_LABELS, self)
        self.currency_box.set_value(CurrencyUnit(context.settings.general.base_currency))
        self.type_box = ChoiceBox({t: ACCOUNT_TYPE_LABELS[t] for t in FIRST_ACCOUNT_NAMES}, self)
        self.name_edit = QLineEdit(self)
        self.name_edit.setMaxLength(120)
        self.balance_edit = AmountEdit(self)
        self.categories_check = QCheckBox("Agregar categorías sugeridas", self)
        self.categories_check.setChecked(True)

        self.form.addRow("Tu moneda:", self.currency_box)
        self.form.addRow("", Note("Tus totales se mostrarán en esta moneda.", self))
        self.form.addRow("Tu primera cuenta:", self.type_box)
        self.form.addRow("Nombre:", self.name_edit)
        self.form.addRow("Saldo de hoy:", self.balance_edit)
        self.form.addRow("", Note("Después podrás agregar más cuentas y tus tarjetas.", self))
        self.form.addRow("Categorías:", self.categories_check)
        self.form.addRow(
            "", Note("Alimentación, transporte, salud y otras. Podrás cambiarlas.", self)
        )
        self.type_box.currentIndexChanged.connect(self._suggest_name)
        self._suggest_name()

    def _suggest_name(self) -> None:
        """Propose a name, but never replace one the user wrote."""
        if self.name_edit.text().strip() in ("", *FIRST_ACCOUNT_NAMES.values()):
            self.name_edit.setText(FIRST_ACCOUNT_NAMES[self.type_box.value()])

    def build_operation(self) -> Callable[[], Any]:
        currency = self.currency_box.value()
        account = AccountInput(
            name=self.name_edit.text(),
            account_type=self.type_box.value(),
            currency=currency,
            initial_balance=self.balance_edit.value_or_none() or Decimal(0),
            initial_balance_date=date.today(),
        )
        with_categories = self.categories_check.isChecked()
        service = self._context.services.start
        paths, settings = self._context.paths, self._context.settings

        def start() -> object:
            # The preference goes first: it can be stored again if the rest fails.
            changes = {"general": {"base_currency": currency.value}}
            updated = save_preferences(
                paths.config_file, settings, changes, system_file=paths.system_config_file
            )
            service.start(account, with_categories=with_categories)
            return updated

        return start
