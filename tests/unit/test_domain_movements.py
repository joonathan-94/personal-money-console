from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from money_console.domain.account import Account
from money_console.domain.balance_calculator import BalanceCalculator
from money_console.domain.enums import (
    AccountNature,
    AccountType,
    CurrencyUnit,
    MovementDirection,
    MovementKind,
)
from money_console.domain.money import Money
from money_console.domain.movement import Movement, MovementValidationError


def test_movement_validation_rules() -> None:
    # EXPENSE requires OUTFLOW and category_id
    with pytest.raises(MovementValidationError):
        Movement(
            account_id=1,
            kind=MovementKind.EXPENSE,
            direction=MovementDirection.INFLOW,  # Invalid
            amount=Money(Decimal("1000"), CurrencyUnit.CLP),
            occurred_on=date(2026, 12, 1),
            category_id=1,
        )

    with pytest.raises(MovementValidationError):
        Movement(
            account_id=1,
            kind=MovementKind.EXPENSE,
            direction=MovementDirection.OUTFLOW,
            amount=Money(Decimal("1000"), CurrencyUnit.CLP),
            occurred_on=date(2026, 12, 1),
            category_id=None,  # Invalid for EXPENSE
        )

    # INCOME requires INFLOW and no category
    with pytest.raises(MovementValidationError):
        Movement(
            account_id=1,
            kind=MovementKind.INCOME,
            direction=MovementDirection.INFLOW,
            amount=Money(Decimal("1000"), CurrencyUnit.CLP),
            occurred_on=date(2026, 12, 1),
            category_id=1,  # Invalid for INCOME
        )


def test_balance_calculator_with_inflows_and_outflows() -> None:
    account = Account(
        id=1,
        name="Cuenta Corriente",
        account_type=AccountType.CHECKING,
        nature=AccountNature.ASSET,
        currency=CurrencyUnit.CLP,
        initial_balance=Money(Decimal("100000"), CurrencyUnit.CLP),
        initial_balance_date=date(2026, 1, 1),
    )

    m1 = Movement(
        id=1,
        account_id=1,
        kind=MovementKind.INCOME,
        direction=MovementDirection.INFLOW,
        amount=Money(Decimal("50000"), CurrencyUnit.CLP),
        occurred_on=date(2026, 1, 5),
    )
    m2 = Movement(
        id=2,
        account_id=1,
        kind=MovementKind.EXPENSE,
        direction=MovementDirection.OUTFLOW,
        amount=Money(Decimal("30000"), CurrencyUnit.CLP),
        occurred_on=date(2026, 1, 10),
        category_id=1,
    )
    m3_deleted = Movement(
        id=3,
        account_id=1,
        kind=MovementKind.EXPENSE,
        direction=MovementDirection.OUTFLOW,
        amount=Money(Decimal("20000"), CurrencyUnit.CLP),
        occurred_on=date(2026, 1, 15),
        category_id=1,
    )
    m3_deleted.soft_delete()

    balance = BalanceCalculator.calculate_balance(account, [m1, m2, m3_deleted])
    # 100,000 + 50,000 - 30,000 = 120,000 (m3 is ignored because it's deleted)
    assert balance == Money(Decimal("120000"), CurrencyUnit.CLP)

    # Totals
    income, expense = BalanceCalculator.calculate_income_and_expense_totals([m1, m2, m3_deleted])
    assert income == Decimal("50000")
    assert expense == Decimal("30000")


def test_adjustment_excluded_from_income_and_expense_totals() -> None:
    account = Account(
        id=1,
        name="Billetera",
        account_type=AccountType.CASH,
        nature=AccountNature.ASSET,
        currency=CurrencyUnit.CLP,
        initial_balance=Money(Decimal("10000"), CurrencyUnit.CLP),
        initial_balance_date=date(2026, 1, 1),
    )
    adj_in = Movement(
        id=1,
        account_id=1,
        kind=MovementKind.ADJUSTMENT,
        direction=MovementDirection.INFLOW,
        amount=Money(Decimal("5000"), CurrencyUnit.CLP),
        occurred_on=date(2026, 1, 2),
        description="Ajuste arqueo",
    )
    adj_out = Movement(
        id=2,
        account_id=1,
        kind=MovementKind.ADJUSTMENT,
        direction=MovementDirection.OUTFLOW,
        amount=Money(Decimal("2000"), CurrencyUnit.CLP),
        occurred_on=date(2026, 1, 3),
    )
    balance = BalanceCalculator.calculate_balance(account, [adj_in, adj_out])
    assert balance == Money(Decimal("13000"), CurrencyUnit.CLP)

    income, expense = BalanceCalculator.calculate_income_and_expense_totals([adj_in, adj_out])
    assert income == Decimal("0")
    assert expense == Decimal("0")

    adj_out.soft_delete()
    assert adj_out.is_deleted is True
    adj_out.restore()
    assert adj_out.is_deleted is False


def test_totals_reject_mixed_currencies() -> None:
    movements = [
        Movement(
            account_id=1,
            kind=MovementKind.INCOME,
            direction=MovementDirection.INFLOW,
            amount=Money(Decimal("100"), unit),
            occurred_on=date(2026, 1, 5),
        )
        for unit in (CurrencyUnit.CLP, CurrencyUnit.USD)
    ]
    with pytest.raises(ValueError, match="different currencies"):
        BalanceCalculator.calculate_income_and_expense_totals(movements)
