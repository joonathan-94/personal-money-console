from __future__ import annotations

from dataclasses import replace
from datetime import date
from decimal import Decimal

import pytest

from money_console.application import AccountInput, MovementInput, TransferInput
from money_console.application.errors import ConflictError, NotFoundError, ValidationError
from money_console.domain.balance_calculator import BalanceCalculator
from money_console.domain.enums import (
    AccountType,
    CurrencyUnit,
    KakeiboGroup,
    MovementKind,
)
from money_console.domain.money import Money
from money_console.domain.movement import MovementValidationError
from money_console.domain.transfer import TransferValidationError

DAY = date(2026, 6, 10)


def _account(services, name, account_type=AccountType.CHECKING, currency=CurrencyUnit.CLP):
    return services.accounts.create(
        AccountInput(name, account_type, currency, Decimal(1000), date(2026, 1, 1))
    ).id


@pytest.fixture
def bank(services) -> int:
    return _account(services, "Banco")


@pytest.fixture
def cash(services) -> int:
    return _account(services, "Billetera", AccountType.CASH)


@pytest.fixture
def dollars(services) -> int:
    return _account(services, "Dólares", AccountType.SAVINGS, CurrencyUnit.USD)


@pytest.fixture
def fees(services) -> int:
    return services.categories.create("Comisiones", KakeiboGroup.EXTRA).id


def _balance(services, account_id) -> Decimal:
    return services.accounts.get(account_id).balance.amount


def test_withdrawal_with_fee(services, uow, bank, cash, fees) -> None:
    transfer = services.transfers.create(
        TransferInput(
            bank, cash, Decimal(300), DAY, "Cajero", fee_amount=Decimal(5), fee_category_id=fees
        )
    )
    assert (_balance(services, bank), _balance(services, cash)) == (695, 1300)
    assert transfer.fee_amount == Money(Decimal(5), CurrencyUnit.CLP)
    assert transfer.rate is None

    movements = services.movements.search().items
    assert sorted(m.kind for m in movements) == ["EXPENSE", "TRANSFER_IN", "TRANSFER_OUT"]
    assert {m.transfer_id for m in movements} == {transfer.id}
    outgoing = next(m for m in movements if m.kind is MovementKind.TRANSFER_OUT)
    assert outgoing.counterpart_account_name == "Billetera"
    # Only the fee is a real expense; the transfer itself is neither income nor expense.
    totals = BalanceCalculator.calculate_income_and_expense_totals(
        list(uow.movements.rows.values())
    )
    assert totals == (0, 5)


def test_credit_card_payment_reduces_the_debt(services, bank) -> None:
    card = services.accounts.create(
        AccountInput(
            "Tarjeta", AccountType.CREDIT, CurrencyUnit.CLP, Decimal(-500), date(2026, 1, 1)
        )
    ).id
    services.transfers.create(TransferInput(bank, card, Decimal(200), DAY))
    assert _balance(services, card) == -300


def test_cross_currency_uses_the_rate_in_force(services, bank, dollars) -> None:
    rate = services.rates.register_manual(CurrencyUnit.USD, Decimal(900), date(2026, 6, 1))
    services.rates.register_manual(CurrencyUnit.USD, Decimal(1000), date(2026, 6, 11))
    data = TransferInput(bank, dollars, Decimal(100), DAY)
    quote = services.transfers.quote(bank, dollars, data.amount, DAY)
    transfer = services.transfers.create(data)
    assert transfer.destination_amount == quote.received == Money(Decimal("0.11"), CurrencyUnit.USD)
    assert transfer.rate.exchange_rate_id == rate.id
    assert transfer.is_received_calculated

    real = services.transfers.update(transfer.id, replace(data, received_amount=Decimal("0.10")))
    assert real.destination_amount.amount == Decimal("0.10")
    assert not real.is_received_calculated
    assert _balance(services, dollars) == Decimal("1000.10")


def test_editing_keeps_the_original_rate_until_the_date_changes(services, bank, dollars) -> None:
    original = services.rates.register_manual(CurrencyUnit.USD, Decimal(900), DAY)
    data = TransferInput(dollars, bank, Decimal(1), DAY)
    transfer = services.transfers.create(data)
    corrected = services.rates.register_manual(CurrencyUnit.USD, Decimal(950), DAY)

    edited = services.transfers.update(transfer.id, replace(data, amount=Decimal(2)))
    assert edited.rate.exchange_rate_id == original.id
    assert edited.destination_amount.amount == 1800
    moved = services.transfers.update(transfer.id, replace(data, occurred_on=date(2026, 6, 12)))
    assert moved.rate.exchange_rate_id == corrected.id


def test_changing_accounts_moves_both_legs(services, bank, cash, dollars) -> None:
    services.rates.register_manual(CurrencyUnit.USD, Decimal(500), DAY)
    data = TransferInput(bank, cash, Decimal(100), DAY)
    transfer = services.transfers.create(data)
    services.transfers.update(transfer.id, replace(data, to_account_id=dollars))
    assert _balance(services, cash) == 1000
    assert _balance(services, dollars) == Decimal("1000.20")
    services.transfers.update(transfer.id, data)
    assert services.transfers.get(transfer.id).rate is None
    assert services.movements.search().total == 2


def test_fee_can_be_added_changed_and_removed(services, bank, cash, fees) -> None:
    data = TransferInput(bank, cash, Decimal(100), DAY)
    with_fee = replace(data, fee_amount=Decimal(5), fee_category_id=fees)
    transfer = services.transfers.create(data)
    services.transfers.update(transfer.id, with_fee)
    services.transfers.update(transfer.id, replace(with_fee, fee_amount=Decimal(7)))
    assert _balance(services, bank) == 893
    assert services.transfers.update(transfer.id, data).fee_amount is None
    assert _balance(services, bank) == 900


def test_delete_and_restore_act_on_the_whole_transfer(services, bank, cash, fees) -> None:
    data = TransferInput(bank, cash, Decimal(100), DAY, fee_amount=Decimal(5), fee_category_id=fees)
    transfer = services.transfers.create(data)
    # Leaves an older removed fee behind, which must not come back on restore.
    services.transfers.update(transfer.id, replace(data, fee_amount=None))
    services.transfers.update(transfer.id, replace(data, fee_amount=Decimal(9)))

    services.transfers.delete(transfer.id)
    services.transfers.delete(transfer.id)
    assert (_balance(services, bank), _balance(services, cash)) == (1000, 1000)
    assert services.movements.search().total == 0
    with pytest.raises(ConflictError):
        services.transfers.update(transfer.id, data)

    assert services.transfers.restore(transfer.id).fee_amount.amount == 9
    assert (_balance(services, bank), _balance(services, cash)) == (891, 1100)
    with pytest.raises(ConflictError):
        services.transfers.restore(transfer.id)


def test_its_movements_cannot_be_changed_directly(services, bank, cash, fees) -> None:
    services.transfers.create(
        TransferInput(bank, cash, Decimal(100), DAY, fee_amount=Decimal(5), fee_category_id=fees)
    )
    data = MovementInput(bank, MovementKind.EXPENSE, Decimal(1), DAY, category_id=fees)
    for movement in services.movements.search().items:
        for action in (
            lambda m=movement: services.movements.update(m.id, data),
            lambda m=movement: services.movements.delete(m.id),
            lambda m=movement: services.movements.restore(m.id),
        ):
            with pytest.raises(ConflictError):
                action()


def test_invalid_transfers_store_nothing(services, uow, bank, cash, dollars, fees) -> None:
    uf = _account(services, "UF", AccountType.SAVINGS, CurrencyUnit.UF)
    valid = TransferInput(bank, cash, Decimal(100), DAY)
    for data, error in (
        (replace(valid, to_account_id=bank), TransferValidationError),
        (replace(valid, amount=Decimal(0)), TransferValidationError),
        (replace(valid, amount=Decimal(-1)), TransferValidationError),
        (replace(valid, received_amount=Decimal(99)), TransferValidationError),
        (replace(valid, to_account_id=99), NotFoundError),
        (replace(valid, to_account_id=dollars), NotFoundError),  # There is no rate yet.
        (replace(valid, from_account_id=dollars, to_account_id=uf), ValidationError),
    ):
        with pytest.raises(error):
            services.transfers.create(data)
    assert uow.transfers.rows == {}

    with pytest.raises(ValidationError):
        services.transfers.create(replace(valid, fee_amount=Decimal(1)))
    with pytest.raises(MovementValidationError):
        services.transfers.create(replace(valid, fee_amount=Decimal(0), fee_category_id=fees))


def test_inactive_accounts_only_stay_on_existing_transfers(services, bank, cash) -> None:
    data = TransferInput(bank, cash, Decimal(100), DAY)
    transfer = services.transfers.create(data)
    services.accounts.deactivate(cash)
    with pytest.raises(ValidationError):
        services.transfers.create(data)
    assert services.transfers.update(transfer.id, replace(data, amount=Decimal(50))).id
    assert _balance(services, cash) == 1050
