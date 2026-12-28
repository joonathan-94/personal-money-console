from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QLineEdit, QListWidget, QListWidgetItem, QWidget

from money_console.application import AppServices, MovementInput, MovementService
from money_console.application.dto import AccountOptionDTO, CategoryDTO, MovementDTO, TagDTO
from money_console.config.settings import AppSettings
from money_console.domain.enums import AccountNature, MovementDirection, MovementKind
from money_console.presentation.formatting import (
    KAKEIBO_GROUP_HINTS,
    KAKEIBO_GROUP_LABELS,
    MOVEMENT_KIND_LABELS,
    InputError,
)
from money_console.presentation.task_runner import TaskRunner
from money_console.presentation.theme import scaled
from money_console.presentation.widgets import AmountEdit, ChoiceBox, DateEdit, FormDialog, Note

TAGS_HEIGHT = 112  # Five tags.


@dataclass(frozen=True, slots=True)
class MovementLookups:
    accounts: tuple[AccountOptionDTO, ...]
    categories: tuple[CategoryDTO, ...]
    tags: tuple[TagDTO, ...]

    @classmethod
    def load(cls, services: AppServices) -> MovementLookups:
        catalog = services.movements.get_catalog()
        return cls(
            accounts=catalog.accounts,
            categories=catalog.categories,
            tags=catalog.tags,
        )

    def accounts_for(self, kind: MovementKind, current_id: int | None = None) -> dict[int, str]:
        """Accounts that can receive the movement, plus the one it already uses."""
        return {
            account.id: f"{account.name} ({account.currency.value})"
            for account in self.accounts
            if account.id == current_id
            or (
                account.is_active
                and (kind is not MovementKind.INCOME or account.nature is AccountNature.ASSET)
            )
        }

    def default_account_id(self, kind: MovementKind, settings: AppSettings) -> int | None:
        """The preferred account or, failing that, the first one in the base currency."""
        available = self.accounts_for(kind)
        if settings.ui.default_account_id in available:
            return settings.ui.default_account_id
        base_currency = settings.general.base_currency
        return next(
            (a.id for a in self.accounts if a.id in available and a.currency == base_currency),
            None,
        )

    def active_categories(self, current_id: int | None = None) -> dict[int, str]:
        return {
            category.id: f"{category.name} · {KAKEIBO_GROUP_LABELS[category.kakeibo_group]}"
            for category in self.categories
            if category.is_active or category.id == current_id
        }


class MovementDialog(FormDialog):
    help_topic = "movimientos"

    def __init__(
        self,
        service: MovementService,
        runner: TaskRunner,
        parent: QWidget,
        kind: MovementKind,
        lookups: MovementLookups,
        settings: AppSettings,
        movement: MovementDTO | None = None,
    ) -> None:
        label = MOVEMENT_KIND_LABELS[kind].lower()
        super().__init__(f"Editar {label}" if movement else f"Nuevo {label}", runner, parent)
        self._service = service
        self._kind = kind
        self._movement = movement

        self.amount_edit = AmountEdit(self)
        account_id = movement.account_id if movement else None
        self.account_box = ChoiceBox(lookups.accounts_for(kind, account_id), self)
        self.account_box.set_value(
            account_id if movement else lookups.default_account_id(kind, settings)
        )
        self.date_edit = DateEdit(movement.occurred_on if movement else None, self)
        self.description_edit = QLineEdit(self)
        self.form.addRow("Monto:", self.amount_edit)

        self.category_box: ChoiceBox | None = None
        if kind is MovementKind.EXPENSE:
            category_id = movement.category_id if movement else None
            self.category_box = ChoiceBox(
                {None: "Selecciona una categoría"} | lookups.active_categories(category_id), self
            )
            self.category_box.set_value(
                movement.category_id if movement else settings.ui.default_category_id
            )
            self.form.addRow("Categoría:", self.category_box)
            self._groups = {c.id: c.kakeibo_group for c in lookups.categories}
            self.hint_label = Note(parent=self)
            self.form.addRow("", self.hint_label)
            self.category_box.currentIndexChanged.connect(self._explain_group)
            self._explain_group()

        self.direction_box: ChoiceBox | None = None
        if kind is MovementKind.ADJUSTMENT:
            self.direction_box = ChoiceBox(
                {
                    MovementDirection.INFLOW: "Aumenta el saldo",
                    MovementDirection.OUTFLOW: "Disminuye el saldo",
                },
                self,
            )
            self.form.addRow("Efecto:", self.direction_box)
            note = Note("Los ajustes corrigen el saldo y no cuentan como ingreso ni gasto.", self)
            self.form.addRow("", note)

        self.form.addRow("Cuenta:", self.account_box)
        self.form.addRow("Fecha:", self.date_edit)
        self.form.addRow("Descripción:", self.description_edit)

        self.tag_list = QListWidget(self)
        self.tag_list.setMaximumHeight(scaled(TAGS_HEIGHT))
        assigned = {tag.id for tag in movement.tags} if movement else set()
        for tag in lookups.tags:
            if tag.is_active or tag.id in assigned:
                item = QListWidgetItem(tag.name, self.tag_list)
                item.setData(Qt.ItemDataRole.UserRole, tag.id)
                checked = tag.id in assigned
                item.setCheckState(Qt.CheckState.Checked if checked else Qt.CheckState.Unchecked)
        if self.tag_list.count():
            self.form.addRow("Etiquetas:", self.tag_list)
        else:
            self.tag_list.hide()

        if movement is None:
            self._initial_category_id = settings.ui.default_category_id
            self.offer_another()
        else:
            self.amount_edit.set_value(movement.amount.amount)
            self.description_edit.setText(movement.description or "")
            if self.direction_box is not None:
                self.direction_box.set_value(movement.direction)

    def _explain_group(self) -> None:
        group = self._groups.get(self.category_box.value())
        self.hint_label.setText(
            KAKEIBO_GROUP_HINTS[group] if group else "Su grupo Kakeibo dice qué tipo de gasto es."
        )

    def prepare_another(self) -> None:
        """Keep the account and the date; the category must be chosen again."""
        self.amount_edit.clear()
        self.description_edit.clear()
        if self.category_box is not None:
            self.category_box.set_value(None)
            self.category_box.set_value(self._initial_category_id)
        for row in range(self.tag_list.count()):
            self.tag_list.item(row).setCheckState(Qt.CheckState.Unchecked)
        self.amount_edit.setFocus()

    def selected_tag_ids(self) -> frozenset[int]:
        items = (self.tag_list.item(row) for row in range(self.tag_list.count()))
        return frozenset(
            item.data(Qt.ItemDataRole.UserRole)
            for item in items
            if item.checkState() == Qt.CheckState.Checked
        )

    def build_operation(self) -> Callable[[], Any]:
        category_id = self.category_box.value() if self.category_box else None
        amount = self.amount_edit.value()
        if self.category_box is not None and category_id is None:
            raise InputError("Selecciona una categoría para el gasto.", self.category_box)
        data = MovementInput(
            account_id=self.account_box.value(),
            kind=self._kind,
            amount=amount,
            occurred_on=self.date_edit.value(),
            description=self.description_edit.text(),
            category_id=category_id,
            direction=self.direction_box.value() if self.direction_box else None,
            exchange_rate_id=self._movement.exchange_rate_id if self._movement else None,
            tag_ids=self.selected_tag_ids(),
        )
        if self._movement is None:
            return lambda: self._service.create(data)
        movement_id = self._movement.id
        return lambda: self._service.update(movement_id, data)
