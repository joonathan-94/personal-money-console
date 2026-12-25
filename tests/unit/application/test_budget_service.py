from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from money_console.application import AccountInput, BudgetInput, MovementInput, TransferInput
from money_console.application.errors import ConflictError, ValidationError
from money_console.domain.enums import (
    AccountType,
    BudgetAlert,
    CurrencyUnit,
    KakeiboGroup,
    MovementDirection,
    MovementKind,
)
from money_console.domain.money import Money
from money_console.domain.period import Period

PERIOD = Period(2026, 2)
DAY = date(2026, 2, 28)


@pytest.fixture
def accounts(services) -> dict[str, int]:
    return {
        currency.value: services.accounts.create(
            AccountInput(
                currency.value, AccountType.CHECKING, currency, Decimal(0), date(2026, 1, 1)
            )
        ).id
        for currency in CurrencyUnit
    }


@pytest.fixture
def coffee(services) -> int:
    return services.categories.create("Café", KakeiboGroup.OPTIONAL).id


@pytest.fixture
def cinema(services) -> int:
    return services.categories.create("Cine", KakeiboGroup.OPTIONAL).id


def _spend(services, account_id, category_id, amount, day=DAY):
    return services.movements.create(
        MovementInput(
            account_id, MovementKind.EXPENSE, Decimal(amount), day, category_id=category_id
        )
    )


def _actuals(services, period=PERIOD) -> list[Decimal]:
    return [budget.actual.amount for budget in services.budgets.get_period(period).budgets]


def test_only_real_expenses_of_the_month_count(services, accounts, coffee, cinema) -> None:
    services.budgets.create(BudgetInput(PERIOD, Decimal(1000), category_id=coffee))
    services.budgets.create(BudgetInput(PERIOD, Decimal(1000), kakeibo_group=KakeiboGroup.OPTIONAL))
    clp = accounts["CLP"]
    _spend(services, clp, coffee, 300, PERIOD.start)
    _spend(services, clp, cinema, 550, PERIOD.end)
    _spend(services, clp, coffee, 7000, PERIOD.shift(-1).end)
    _spend(services, clp, coffee, 7000, PERIOD.shift(1).start)
    services.movements.delete(_spend(services, clp, coffee, 7000).id)
    services.movements.create(MovementInput(clp, MovementKind.INCOME, Decimal(7000), DAY))
    services.movements.create(
        MovementInput(
            clp,
            MovementKind.ADJUSTMENT,
            Decimal(7000),
            DAY,
            direction=MovementDirection.OUTFLOW,
        )
    )
    cash = services.accounts.create(
        AccountInput("Caja", AccountType.CASH, CurrencyUnit.CLP, Decimal(0), DAY)
    ).id
    # The fee is a real expense, the transferred amount is not.
    services.transfers.create(
        TransferInput(clp, cash, Decimal(7000), DAY, fee_amount=Decimal(1), fee_category_id=cinema)
    )

    group, category = services.budgets.get_period(PERIOD).budgets
    assert (group.kakeibo_group, group.actual.amount) == (KakeiboGroup.OPTIONAL, 851)
    assert group.alert is BudgetAlert.NEAR_LIMIT
    assert (category.category_name, category.actual.amount) == ("Café", 300)
    assert category.alert is BudgetAlert.NONE
    relaxed = services.budgets.get_period(PERIOD, alert_threshold=90).budgets[0]
    assert relaxed.alert is BudgetAlert.NONE


def test_foreign_expenses_use_the_rate_of_their_date(services, accounts, coffee) -> None:
    services.budgets.create(BudgetInput(PERIOD, Decimal(50000), category_id=coffee))
    _spend(services, accounts["USD"], coffee, 10)
    _spend(services, accounts["CLP"], coffee, 100)
    budget = services.budgets.get_period(PERIOD).budgets[0]
    assert budget.actual.amount == 100
    assert budget.unconverted == (Money(Decimal(10), CurrencyUnit.USD),)
    with pytest.raises(ValidationError, match="USD"):
        services.budgets.close_period(PERIOD)

    services.rates.register_manual(CurrencyUnit.USD, Decimal(900), DAY)
    services.rates.register_manual(CurrencyUnit.USD, Decimal(5000), PERIOD.shift(1).start)
    budget = services.budgets.get_period(PERIOD).budgets[0]
    assert (budget.actual.amount, budget.unconverted) == (9100, ())

    services.rates.register_manual(CurrencyUnit.UF, Decimal(40000), DAY)
    services.budgets.update(budget.id, Decimal("1.5"), CurrencyUnit.UF)
    # USD 10 = $9.000 = UF 0,2250 and $100 = UF 0,0025.
    assert _actuals(services) == [Decimal("0.2275")]


def test_closed_month_keeps_its_history(services, accounts, coffee, cinema) -> None:
    services.budgets.create(BudgetInput(PERIOD, Decimal(1000), category_id=coffee))
    spent = _spend(services, accounts["CLP"], coffee, 400)
    services.budgets.close_period(PERIOD)
    services.movements.delete(spent.id)
    _spend(services, accounts["CLP"], coffee, 50)

    view = services.budgets.get_period(PERIOD)
    assert view.is_closed and view.has_ended
    assert _actuals(services) == [400]
    budget_id = view.budgets[0].id
    for action in (
        lambda: services.budgets.update(budget_id, Decimal(1), CurrencyUnit.CLP),
        lambda: services.budgets.delete(budget_id),
        lambda: services.budgets.create(BudgetInput(PERIOD, Decimal(1), category_id=cinema)),
        lambda: services.budgets.close_period(PERIOD),
    ):
        with pytest.raises(ConflictError):
            action()

    services.budgets.reopen_period(PERIOD)
    assert _actuals(services) == [50]
    with pytest.raises(ConflictError):
        services.budgets.reopen_period(PERIOD)


def test_rules_when_creating_and_closing(services, coffee, cinema) -> None:
    current = Period.current()
    services.budgets.create(BudgetInput(current, Decimal(10), category_id=coffee))
    services.budgets.create(BudgetInput(current.shift(1), Decimal(10), category_id=coffee))
    with pytest.raises(ConflictError):
        services.budgets.create(BudgetInput(current, Decimal(10), category_id=coffee))
    with pytest.raises(ValidationError):
        services.budgets.close_period(current)
    services.categories.deactivate(cinema)
    with pytest.raises(ValidationError):
        services.budgets.create(BudgetInput(current, Decimal(10), category_id=cinema))

    services.budgets.delete(services.budgets.get_period(current).budgets[0].id)
    assert services.budgets.get_period(current).budgets == ()
