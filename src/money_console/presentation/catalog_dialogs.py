"""Forms for accounts, categories and tags."""

from __future__ import annotations

from collections.abc import Callable
from decimal import Decimal
from typing import Any

from PySide6.QtWidgets import QLabel, QLineEdit, QWidget

from money_console.application import (
    AccountInput,
    AccountService,
    CategoryService,
    TagService,
)
from money_console.application.dto import AccountDTO, CategoryDTO, TagDTO
from money_console.domain.enums import AccountNature, AccountType, CurrencyUnit
from money_console.presentation.formatting import (
    ACCOUNT_NATURE_LABELS,
    ACCOUNT_TYPE_LABELS,
    CURRENCY_LABELS,
    KAKEIBO_GROUP_HINTS,
    KAKEIBO_GROUP_LABELS,
)
from money_console.presentation.task_runner import TaskRunner
from money_console.presentation.widgets import AmountEdit, ChoiceBox, DateEdit, FormDialog, Note


class AccountDialog(FormDialog):
    help_topic = "cuentas"

    def __init__(
        self,
        service: AccountService,
        runner: TaskRunner,
        parent: QWidget,
        account: AccountDTO | None = None,
        *,
        default_currency: CurrencyUnit = CurrencyUnit.CLP,
    ) -> None:
        super().__init__("Editar cuenta" if account else "Nueva cuenta", runner, parent)
        self._service = service
        self._account = account

        self.name_edit = QLineEdit(self)
        self.name_edit.setMaxLength(120)
        self.type_box = ChoiceBox(ACCOUNT_TYPE_LABELS, self)
        self.nature_box = ChoiceBox(ACCOUNT_NATURE_LABELS, self)
        self.currency_box = ChoiceBox(CURRENCY_LABELS, self)
        self.balance_label = QLabel(self)
        self.balance_edit = AmountEdit(self)
        self.date_edit = DateEdit(parent=self)

        self.form.addRow("Nombre:", self.name_edit)
        self.form.addRow("Tipo:", self.type_box)
        self.form.addRow("Representa:", self.nature_box)
        self.form.addRow("Moneda:", self.currency_box)
        self.form.addRow(self.balance_label, self.balance_edit)
        self.form.addRow("Fecha del saldo:", self.date_edit)

        self.type_box.currentIndexChanged.connect(self._sync_nature)
        self.nature_box.currentIndexChanged.connect(self._sync_balance_label)
        self.currency_box.set_value(default_currency)
        if account is not None:
            self.name_edit.setText(account.name)
            self.type_box.set_value(account.account_type)
            self.nature_box.set_value(account.nature)
            self.currency_box.set_value(account.currency)
            self.balance_edit.set_value(self._sign * account.initial_balance.amount)
            self.date_edit.set_value(account.initial_balance_date)
        self._sync_nature()

    @property
    def _sign(self) -> int:
        """Debt is typed as a positive amount but stored as a negative balance."""
        return -1 if self.nature_box.value() is AccountNature.LIABILITY else 1

    def _sync_nature(self) -> None:
        account_type = self.type_box.value()
        self.nature_box.setEnabled(account_type is AccountType.OTHER)
        if account_type is not AccountType.OTHER:
            is_credit = account_type is AccountType.CREDIT
            self.nature_box.set_value(AccountNature.LIABILITY if is_credit else AccountNature.ASSET)
        self._sync_balance_label()

    def _sync_balance_label(self) -> None:
        is_debt = self.nature_box.value() is AccountNature.LIABILITY
        self.balance_label.setText("Deuda inicial:" if is_debt else "Saldo inicial:")

    def build_operation(self) -> Callable[[], Any]:
        data = AccountInput(
            name=self.name_edit.text(),
            account_type=self.type_box.value(),
            nature=self.nature_box.value(),
            currency=self.currency_box.value(),
            initial_balance=self._sign * (self.balance_edit.value_or_none() or Decimal(0)),
            initial_balance_date=self.date_edit.value(),
        )
        if self._account is None:
            return lambda: self._service.create(data)
        account_id = self._account.id
        return lambda: self._service.update(account_id, data)


class CategoryDialog(FormDialog):
    help_topic = "categorias"

    def __init__(
        self,
        service: CategoryService,
        runner: TaskRunner,
        parent: QWidget,
        category: CategoryDTO | None = None,
    ) -> None:
        super().__init__("Editar categoría" if category else "Nueva categoría", runner, parent)
        self._service = service
        self._category = category
        self.name_edit = QLineEdit(self)
        self.name_edit.setMaxLength(80)
        self.group_box = ChoiceBox(KAKEIBO_GROUP_LABELS, self)
        self.form.addRow("Nombre:", self.name_edit)
        self.form.addRow("Grupo Kakeibo:", self.group_box)
        self.hint_label = Note(parent=self)
        self.form.addRow("", self.hint_label)
        self.group_box.currentIndexChanged.connect(self._explain_group)
        self._explain_group()
        if category is not None:
            self.name_edit.setText(category.name)
            self.group_box.set_value(category.kakeibo_group)

    def _explain_group(self) -> None:
        self.hint_label.setText(KAKEIBO_GROUP_HINTS[self.group_box.value()])

    def build_operation(self) -> Callable[[], Any]:
        name, group = self.name_edit.text(), self.group_box.value()
        if self._category is None:
            return lambda: self._service.create(name, group)
        category_id = self._category.id
        return lambda: self._service.update(category_id, name, group)


class TagDialog(FormDialog):
    help_topic = "etiquetas"

    def __init__(
        self,
        service: TagService,
        runner: TaskRunner,
        parent: QWidget,
        tag: TagDTO | None = None,
    ) -> None:
        super().__init__("Editar etiqueta" if tag else "Nueva etiqueta", runner, parent)
        self._service = service
        self._tag = tag
        self.name_edit = QLineEdit(tag.name if tag else "", self)
        self.name_edit.setMaxLength(60)
        self.form.addRow("Nombre:", self.name_edit)

    def build_operation(self) -> Callable[[], Any]:
        name = self.name_edit.text()
        if self._tag is None:
            return lambda: self._service.create(name)
        tag_id = self._tag.id
        return lambda: self._service.rename(tag_id, name)
