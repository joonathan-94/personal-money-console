from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QLabel, QLineEdit, QWidget

from money_console.application import TransferInput, TransferService
from money_console.application.dto import AccountDTO, TransferDTO, TransferQuote
from money_console.config.settings import AppSettings
from money_console.domain.enums import AccountNature, AccountType
from money_console.domain.money import Money
from money_console.presentation.errors import error_message
from money_console.presentation.formatting import InputError, format_date, format_decimal
from money_console.presentation.movement_dialog import MovementLookups
from money_console.presentation.task_runner import TaskRunner
from money_console.presentation.widgets import AmountEdit, ChoiceBox, DateEdit, FormDialog

QUOTE_DELAY_MS = 250
QUOTE_LINES = 3


@dataclass(frozen=True, slots=True)
class CardPayment:
    """A transfer to a credit card. Without an amount, the user writes it."""

    card_id: int
    amount: Money | None


def payment_accounts(
    lookups: MovementLookups, card_id: int
) -> tuple[list[AccountDTO], list[AccountDTO]]:
    """Return the accounts with own money, from which a card can be paid, and the card."""
    return (
        [a for a in lookups.accounts if a.is_active and a.nature is AccountNature.ASSET],
        [a for a in lookups.accounts if a.id == card_id],
    )


def transfer_accounts(
    lookups: MovementLookups, *, withdrawal: bool, transfer: TransferDTO | None = None
) -> tuple[list[AccountDTO], list[AccountDTO]]:
    """Return the accounts available as source and destination.

    A withdrawal goes from an asset account that is not cash to a cash account.
    """

    def is_available(account: AccountDTO, current_id: int | None) -> bool:
        return account.is_active or account.id == current_id

    sources = [
        account
        for account in lookups.accounts
        if is_available(account, transfer.from_account_id if transfer else None)
        and (
            not withdrawal
            or (
                account.nature is AccountNature.ASSET
                and account.account_type is not AccountType.CASH
            )
        )
    ]
    destinations = [
        account
        for account in lookups.accounts
        if is_available(account, transfer.to_account_id if transfer else None)
        and (not withdrawal or account.account_type is AccountType.CASH)
    ]
    return sources, destinations


def _labels(accounts: list[AccountDTO]) -> dict[int, str]:
    return {account.id: f"{account.name} ({account.currency.value})" for account in accounts}


class TransferDialog(FormDialog):
    help_topic = "transferencias"

    def __init__(
        self,
        service: TransferService,
        runner: TaskRunner,
        parent: QWidget,
        lookups: MovementLookups,
        settings: AppSettings,
        transfer: TransferDTO | None = None,
        *,
        withdrawal: bool = False,
        payment: CardPayment | None = None,
    ) -> None:
        title = "Retiro de efectivo" if withdrawal else "Nueva transferencia"
        if payment is not None:
            title = "Pagar tarjeta"
        super().__init__("Editar transferencia" if transfer else title, runner, parent)
        if payment is not None:
            self.help_topic = "tarjetas"
        self._service = service
        self._transfer = transfer
        self._accounts = {account.id: account for account in lookups.accounts}
        self._last_quote = 0

        self._payment = payment
        self._placed_in: AmountEdit | None = None
        if payment is None:
            sources, destinations = transfer_accounts(
                lookups, withdrawal=withdrawal, transfer=transfer
            )
        else:
            sources, destinations = payment_accounts(lookups, payment.card_id)
        self.from_box = ChoiceBox(_labels(sources), self)
        self.to_box = ChoiceBox(_labels(destinations), self)
        self.amount_label = QLabel(self)
        self.amount_edit = AmountEdit(self)
        self.date_edit = DateEdit(transfer.occurred_on if transfer else None, self)
        self.received_label = QLabel(self)
        self.received_edit = AmountEdit(self)
        self.quote_label = QLabel(self)
        self.quote_label.setWordWrap(True)
        self.quote_label.setAlignment(Qt.AlignmentFlag.AlignTop)
        # Its text arrives later and the form does not grow by itself.
        self.quote_label.setMinimumHeight(self.fontMetrics().lineSpacing() * QUOTE_LINES)
        self.description_edit = QLineEdit(self)
        self.fee_label = QLabel(self)
        self.fee_edit = AmountEdit(self, placeholder="Sin comisión")
        fee_category_id = transfer.fee_category_id if transfer else None
        self.fee_category_box = ChoiceBox(
            {None: "Selecciona una categoría"} | lookups.active_categories(fee_category_id), self
        )

        self.form.addRow("Desde:", self.from_box)
        self.form.addRow("Hacia:", self.to_box)
        self.form.addRow(self.amount_label, self.amount_edit)
        self.form.addRow("Fecha:", self.date_edit)
        self.form.addRow(self.received_label, self.received_edit)
        self.form.addRow("", self.quote_label)
        self.form.addRow("Descripción:", self.description_edit)
        self.form.addRow(self.fee_label, self.fee_edit)
        self.form.addRow("Categoría de la comisión:", self.fee_category_box)

        if transfer is not None:
            self._fill(transfer)
        else:
            self._choose_defaults(sources, destinations, settings)
        if payment is not None:
            self.description_edit.setText(f"Pago de {destinations[0].name}")

        self._quote_timer = QTimer(self)
        self._quote_timer.setSingleShot(True)
        self._quote_timer.setInterval(QUOTE_DELAY_MS)
        self._quote_timer.timeout.connect(self._request_quote)
        self.from_box.currentIndexChanged.connect(self._sync_currencies)
        self.to_box.currentIndexChanged.connect(self._sync_currencies)
        self.amount_edit.textChanged.connect(lambda _text: self._quote_timer.start())
        self.date_edit.dateChanged.connect(lambda _date: self._quote_timer.start())
        self.fee_edit.textChanged.connect(self._sync_fee)
        self._sync_currencies()
        self._sync_fee()

    def _fill(self, transfer: TransferDTO) -> None:
        self.from_box.set_value(transfer.from_account_id)
        self.to_box.set_value(transfer.to_account_id)
        self.amount_edit.set_value(transfer.source_amount.amount)
        self.description_edit.setText(transfer.description or "")
        if not transfer.is_received_calculated:
            self.received_edit.set_value(transfer.destination_amount.amount)
        if transfer.fee_amount is not None:
            self.fee_edit.set_value(transfer.fee_amount.amount)
            self.fee_category_box.set_value(transfer.fee_category_id)

    def _choose_defaults(
        self, sources: list[AccountDTO], destinations: list[AccountDTO], settings: AppSettings
    ) -> None:
        """Start with the preferred account and, if possible, avoid a currency conversion."""
        is_payment = self._payment is not None
        source = max(
            sources,
            key=lambda account: (
                is_payment and account.currency is destinations[0].currency,
                account.id == settings.ui.default_account_id,
                is_payment and account.account_type is AccountType.CHECKING,
                account.currency == settings.general.base_currency,
            ),
        )
        destination = max(
            (account for account in destinations if account.id != source.id),
            key=lambda account: account.currency is source.currency,
        )
        self.from_box.set_value(source.id)
        self.to_box.set_value(destination.id)

    @property
    def is_cross_currency(self) -> bool:
        source = self._accounts[self.from_box.value()]
        destination = self._accounts[self.to_box.value()]
        return source.currency is not destination.currency

    def _sync_currencies(self) -> None:
        source = self._accounts[self.from_box.value()]
        destination = self._accounts[self.to_box.value()]
        self.amount_label.setText(f"Monto en {source.currency.value}:")
        self.fee_label.setText(f"Comisión en {source.currency.value}:")
        self.received_label.setText(f"Recibido en {destination.currency.value}:")
        self.form.setRowVisible(self.received_edit, self.is_cross_currency)
        self.form.setRowVisible(self.quote_label, self.is_cross_currency)
        self._place_payment()
        self._request_quote()

    def _place_payment(self) -> None:
        """Write what the card asks for in the field that has its currency."""
        if self._payment is None or self._payment.amount is None:
            return
        field = self.received_edit if self.is_cross_currency else self.amount_edit
        if field is not self._placed_in:
            if self._placed_in is not None:
                self._placed_in.clear()
            field.set_value(self._payment.amount.amount)
            self._placed_in = field

    def _sync_fee(self) -> None:
        self.fee_category_box.setEnabled(bool(self.fee_edit.text().strip()))

    def _request_quote(self) -> None:
        self._quote_timer.stop()
        self._last_quote += 1
        request = self._last_quote
        self.received_edit.setPlaceholderText("Según la tasa")
        self.quote_label.setText("")
        if not self.is_cross_currency:
            return
        try:
            amount = self.amount_edit.value()
        except InputError:
            return
        source_id, destination_id = self.from_box.value(), self.to_box.value()
        on_date = self.date_edit.value()
        transfer_id = self._transfer.id if self._transfer else None

        def deliver(show: Callable[[Any], None], value: object) -> None:
            if request == self._last_quote:
                show(value)

        self._runner.run(
            lambda: self._service.quote(
                source_id, destination_id, amount, on_date, transfer_id=transfer_id
            ),
            lambda quote: deliver(self._show_quote, quote),
            lambda exc: deliver(self._show_quote_error, exc),
            owner=self,
        )

    def _show_quote(self, quote: TransferQuote) -> None:
        self.received_edit.setPlaceholderText(format_decimal(quote.received.amount))
        if quote.rate is not None:
            self.quote_label.setText(
                f"1 {quote.rate.rate_type.value} = ${format_decimal(quote.rate.value_clp, 2)} "
                f"({format_date(quote.rate.effective_date)}, {quote.rate.source}). "
                "Si tu banco aplicó otro valor, escribe el monto que llegó."
            )

    def _show_quote_error(self, exc: Exception) -> None:
        self.quote_label.setText(error_message(exc))

    def build_operation(self) -> Callable[[], Any]:
        amount = self.amount_edit.value()
        fee_amount = self.fee_edit.value_or_none()
        if fee_amount is not None and self.fee_category_box.value() is None:
            raise InputError("Selecciona una categoría para la comisión.", self.fee_category_box)
        data = TransferInput(
            from_account_id=self.from_box.value(),
            to_account_id=self.to_box.value(),
            amount=amount,
            occurred_on=self.date_edit.value(),
            description=self.description_edit.text(),
            received_amount=(
                self.received_edit.value_or_none() if self.is_cross_currency else None
            ),
            fee_amount=fee_amount,
            fee_category_id=self.fee_category_box.value() if fee_amount is not None else None,
        )
        if self._transfer is None:
            return lambda: self._service.create(data)
        transfer_id = self._transfer.id
        return lambda: self._service.update(transfer_id, data)
