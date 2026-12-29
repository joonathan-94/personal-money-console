from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass, field, replace
from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import QListWidget, QListWidgetItem, QWidget

from money_console.application import AppServices, MovementInput, MovementService
from money_console.application.dto import AccountOptionDTO, CategoryDTO, MovementDTO, TagDTO
from money_console.config.settings import AppSettings
from money_console.domain.credit_card import (
    MAX_INSTALLMENTS,
    CardEntry,
    CardTerms,
    installment_of,
)
from money_console.domain.enums import AccountNature, MovementKind
from money_console.domain.habits import Habits, Proposal
from money_console.domain.money import Money, round_to_unit
from money_console.presentation.formatting import (
    DIRECTION_LABELS,
    KAKEIBO_GROUP_HINTS,
    KAKEIBO_GROUP_LABELS,
    MOVEMENT_KIND_LABELS,
    InputError,
    format_date,
)
from money_console.presentation.suggestions import DescriptionEdit, ProposedField
from money_console.presentation.task_runner import TaskRunner
from money_console.presentation.theme import scaled
from money_console.presentation.widgets import (
    AmountEdit,
    ChoiceBox,
    DateEdit,
    FormDialog,
    Note,
    NumberEdit,
)

TAGS_HEIGHT = 112  # Five tags.


def describe_purchase(terms: CardTerms, purchase: CardEntry) -> str:
    """Say when a purchase with a card will have to be paid."""
    first = terms.statement_of(purchase.occurred_on)
    closing, due = format_date(first.closing), format_date(first.due)
    count = purchase.installments
    if count == 1:
        return f"Entra en el estado que cierra el {closing} y se paga hasta el {due}."
    asked = purchase.asked_in(terms, first)
    share = installment_of(purchase.amount, count)
    amounts = f"{count} cuotas de {share}"
    if asked is not None and asked[1] != share:
        amounts = f"Una cuota de {asked[1]} y {count - 1} de {share}"
    return f"{amounts}. La primera entra en el estado que cierra el {closing}."


@dataclass(frozen=True, slots=True)
class MovementLookups:
    """What the forms can offer."""

    accounts: tuple[AccountOptionDTO, ...]
    categories: tuple[CategoryDTO, ...]
    tags: tuple[TagDTO, ...]
    habits: Habits = field(default_factory=Habits)

    @classmethod
    def load(cls, services: AppServices, habits_of: MovementKind | None = None) -> MovementLookups:
        """Read what can be chosen and, on request, what is usual for a kind of movement."""
        catalog = services.movements.get_catalog()
        lookups = cls(catalog.accounts, catalog.categories, catalog.tags)
        if habits_of is None:
            return lookups
        habits = services.movements.get_habits(
            habits_of,
            accounts=lookups.accounts_for(habits_of),
            categories=lookups.active_categories(),
        )
        return replace(lookups, habits=habits)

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
    """Form of an income, an expense or an adjustment.

    The description goes first because the rest can be filled in from it.
    """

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
        self._habits = lookups.habits
        self._proposal = Proposal()
        self._proposed_from = ""
        self._has_news = False  # Something was filled in and the user may not have seen it.
        self._looks_for_mistakes = settings.ui.suggestions
        self._accounts = {account.id: account for account in lookups.accounts}

        self.description_edit = DescriptionEdit(
            self._habits, {category.id: category.name for category in lookups.categories}, self
        )
        self.description_edit.setPlaceholderText("Opcional, por ejemplo «Café»")
        self.amount_edit = AmountEdit(self)
        account_id = movement.account_id if movement else None
        self.account_box = ChoiceBox(lookups.accounts_for(kind, account_id), self)
        self.account_box.set_value(
            account_id if movement else lookups.default_account_id(kind, settings)
        )
        self.date_edit = DateEdit(movement.occurred_on if movement else None, self)
        self.category_box: ChoiceBox | None = None
        self.direction_box: ChoiceBox | None = None

        self.form.addRow("Descripción:", self.description_edit)
        self.proposal_label = Note(parent=self, lines=2)
        self.form.addRow("", self.proposal_label)
        self.form.setRowVisible(self.proposal_label, movement is None and settings.ui.suggestions)
        self.form.addRow("Monto:", self.amount_edit)
        if kind is MovementKind.EXPENSE:
            self._add_category(lookups, movement, settings.ui.default_category_id)
        elif kind is MovementKind.ADJUSTMENT:
            self._add_direction()
        self.form.addRow("Cuenta:", self.account_box)
        self.form.addRow("Fecha:", self.date_edit)
        self._cards = {account.id: account for account in lookups.accounts if account.card}
        if kind is MovementKind.EXPENSE:
            self._add_installments(movement)
        self._add_tags(lookups, movement)

        if movement is None:
            self._add_proposals()
            self.offer_another()
        else:
            self.amount_edit.set_value(movement.amount.amount)
            self.description_edit.setText(movement.description or "")
            if self.direction_box is not None:
                self.direction_box.set_value(movement.direction)
        boxes = (self.category_box, self.direction_box, self.account_box)
        self.ask_again_after(
            self.description_edit.textChanged,
            self.amount_edit.textChanged,
            self.date_edit.dateChanged,
            *(box.currentIndexChanged for box in boxes if box is not None),
        )

    def _add_category(
        self, lookups: MovementLookups, movement: MovementDTO | None, default_id: int | None
    ) -> None:
        category_id = movement.category_id if movement else None
        self.category_box = ChoiceBox(
            {None: "Selecciona una categoría"} | lookups.active_categories(category_id), self
        )
        self.category_box.set_value(category_id if movement else default_id)
        self.form.addRow("Categoría:", self.category_box)
        self._groups = {c.id: c.kakeibo_group for c in lookups.categories}
        self.hint_label = Note(parent=self, lines=2)
        self.form.addRow("", self.hint_label)
        self.category_box.currentIndexChanged.connect(self._explain_group)
        self._explain_group()

    def _add_direction(self) -> None:
        self.direction_box = ChoiceBox(DIRECTION_LABELS, self)
        self.form.addRow("Efecto:", self.direction_box)
        note = Note("Los ajustes corrigen el saldo y no cuentan como ingreso ni gasto.", self)
        self.form.addRow("", note)

    def _add_tags(self, lookups: MovementLookups, movement: MovementDTO | None) -> None:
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

    def _add_proposals(self) -> None:
        self._amount = ProposedField(self.amount_edit)
        self._account = ProposedField(self.account_box)
        self._category = ProposedField(self.category_box) if self.category_box else None
        self.description_edit.editingFinished.connect(self._propose)
        self.description_edit.decided.connect(self._go_to_amount)
        # An amount in another currency would no longer be right.
        self.account_box.activated.connect(self._fill_in)
        self._fill_in()

    def _propose(self) -> None:
        """Fill in what usually goes with the description, unless it is the one of before."""
        description = self.description_edit.text().strip()
        if description != self._proposed_from:
            self._proposed_from = description
            self._proposal = self._habits.recall(description)
            self._has_news = self._fill_in()

    def _fill_in(self) -> bool:
        """Show the proposal in the fields the user has not decided. Tell if there is any."""
        proposal, filled = self._proposal, []
        if self._category is not None and self._category.propose(proposal.category_id):
            filled.append("categoría")
        if self._account.propose(proposal.account_id):
            filled.append("cuenta")
        amount, account = proposal.amount, self._accounts.get(self.account_box.value())
        is_same_currency = amount and account and account.currency is amount.unit
        if self._amount.propose(amount.amount if is_same_currency else None):
            filled.append("monto")
        self.proposal_label.setText(self._explain_proposal(filled))
        return bool(filled)

    def _explain_proposal(self, filled: Sequence[str]) -> str:
        if not self._proposed_from:
            if self._habits.is_empty:
                return "Cuando la repitas, el resto se completará con lo que registraste antes."
            return "Escribe o pulsa ↓ para elegir una que ya usaste y completar el resto."
        parts = []
        if filled:
            *first, last = filled
            names = f"{', '.join(first)} y {last}" if first else last
            parts.append(f"Completado con tu historial: {names}.")
        past = self._proposal.last
        if past is not None and "monto" not in filled:
            parts.append(f"La última vez: {past.money}, el {format_date(past.occurred_on)}.")
        return " ".join(parts)

    def _go_to_amount(self) -> None:
        """Leave the description to check what comes from it, with the amount ready to change."""
        self._propose()
        self._has_news = False
        self.amount_edit.setFocus(Qt.FocusReason.TabFocusReason)

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802
        # Enter saves, but never what was filled in a moment ago and nobody has seen.
        if (
            event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter)
            and self._movement is None
            and self.focusWidget() is self.description_edit
            and (self._has_news or self.amount_edit.is_empty)
        ):
            self._go_to_amount()
            return
        super().keyPressEvent(event)

    def _add_installments(self, movement: MovementDTO | None) -> None:
        """Only for a card with a closing day, or to correct what already has installments."""
        count = movement.installments if movement else None
        self._keeps_installments = count is not None
        self.installments_edit = NumberEdit(1, MAX_INSTALLMENTS, count or 1, self)
        self.installments_edit.setSpecialValueText("Sin cuotas")
        self.card_label = Note(parent=self, lines=2)
        self.form.addRow("Cuotas sin interés:", self.installments_edit)
        self.form.addRow("", self.card_label)
        for changed in (
            self.account_box.currentIndexChanged,
            self.installments_edit.valueChanged,
            self.amount_edit.textChanged,
            self.date_edit.dateChanged,
        ):
            changed.connect(self._sync_installments)
        self._sync_installments()

    def _sync_installments(self) -> None:
        card = self._cards.get(self.account_box.value())
        shown = card is not None or self._keeps_installments
        self.form.setRowVisible(self.installments_edit, shown)
        self.form.setRowVisible(self.card_label, card is not None)
        if card is None:
            return
        try:
            amount = round_to_unit(self.amount_edit.value(), card.currency)
        except InputError:
            self.card_label.setText("El gasto cuenta completo en su fecha.")
            return
        purchase = CardEntry(
            self.date_edit.value(), Money(amount, card.currency), self.installments_edit.value()
        )
        self.card_label.setText(describe_purchase(card.card, purchase))
        self.make_room()

    def _read_installments(self) -> int | None:
        if self._kind is not MovementKind.EXPENSE:
            return None
        used = self.form.isRowVisible(self.installments_edit) and self.installments_edit.value() > 1
        return self.installments_edit.value() if used else None

    def _explain_group(self) -> None:
        group = self._groups.get(self.category_box.value())
        self.hint_label.setText(
            KAKEIBO_GROUP_HINTS[group] if group else "Su grupo Kakeibo dice qué tipo de gasto es."
        )

    def prepare_another(self) -> None:
        """Keep the account and the date; the rest starts again."""
        self.description_edit.clear()
        self._proposed_from, self._proposal = "", Proposal()
        self._account.keep()
        self._amount.start_again()
        if self._category is not None:
            self._category.start_again()
            self.installments_edit.setValue(1)
        self._fill_in()
        for row in range(self.tag_list.count()):
            self.tag_list.item(row).setCheckState(Qt.CheckState.Unchecked)
        self.description_edit.setFocus()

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
            installments=self._read_installments(),
        )
        ask = self._looks_for_mistakes and not self.is_confirmed
        if self._movement is None:
            return lambda: self._service.create(data, ask=ask)
        movement_id = self._movement.id
        return lambda: self._service.update(movement_id, data, ask=ask)
