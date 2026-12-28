"""What the user types is checked in every way of recording money."""

from __future__ import annotations

from dataclasses import replace
from datetime import date, timedelta
from decimal import Decimal

import pytest

from money_console.application import (
    AccountInput,
    AllocationInput,
    GoalInput,
    MovementInput,
    TransferInput,
)
from money_console.application.checks import MAX_TEXT_LENGTH
from money_console.application.csv_service import CsvKind
from money_console.application.errors import ValidationError
from money_console.domain.enums import (
    AccountType,
    AllocationDirection,
    CurrencyUnit,
    MovementKind,
)
from money_console.domain.period import business_today

CLP = CurrencyUnit.CLP
TODAY = business_today()


@pytest.fixture
def account(services) -> AccountInput:
    return AccountInput("Caja", AccountType.CASH, CLP, Decimal(0), TODAY)


@pytest.fixture
def income(services, account) -> MovementInput:
    account_id = services.accounts.create(account).id
    return MovementInput(account_id, MovementKind.INCOME, Decimal(10), TODAY)


@pytest.mark.parametrize("day", [date(26, 1, 1), date(1969, 12, 31), date(2206, 1, 1)])
def test_dates_that_can_only_be_a_mistake(services, uow, account, income, day) -> None:
    other = services.accounts.create(replace(account, name="Banco")).id
    goal = services.goals.create(GoalInput("Viaje", Decimal(100), CLP)).id
    saved = services.movements.create(income)
    transfer = TransferInput(income.account_id, other, Decimal(1), day)
    contribution = AllocationInput(AllocationDirection.CONTRIBUTION, Decimal(1), day)
    commits = uow.commits
    for operation in (
        lambda: services.accounts.create(replace(account, initial_balance_date=day)),
        lambda: services.accounts.update(other, replace(account, initial_balance_date=day)),
        lambda: services.movements.create(replace(income, occurred_on=day)),
        lambda: services.movements.update(saved.id, replace(income, occurred_on=day)),
        lambda: services.transfers.create(transfer),
        lambda: services.goals.allocate(goal, contribution),
        lambda: services.rates.register_manual(CurrencyUnit.USD, Decimal(900), day),
    ):
        with pytest.raises(ValidationError, match=f"{day.year} no parece correcta"):
            operation()
    assert uow.commits == commits


def test_planned_and_old_dates_are_fine(services, income) -> None:
    for day in (date(1970, 1, 1), TODAY + timedelta(days=366)):
        assert services.movements.create(replace(income, occurred_on=day)).occurred_on == day


def test_very_long_descriptions(services, income) -> None:
    longest = "ñ" * MAX_TEXT_LENGTH
    assert services.movements.create(replace(income, description=longest)).description == longest
    with pytest.raises(ValidationError, match="hasta 500 caracteres"):
        services.movements.create(replace(income, description=longest + "o"))


def test_imported_rows_follow_the_same_rules(services, income) -> None:
    text = (
        "fecha;tipo;cuenta;monto;descripcion\n"
        f"{TODAY};Ingreso;Caja;1;bien\n"
        "2206-01-01;Ingreso;Caja;1;\n"
        f"{TODAY};Ingreso;Caja;1;{'x' * 501}\n"
    )
    summary = services.csv.preview(CsvKind.MOVEMENTS, text)
    assert [(issue.row, issue.is_error) for issue in summary.issues] == [(3, True), (4, True)]
    text = "nombre;tipo;moneda;saldo_inicial;fecha_saldo_inicial\nBanco;Efectivo;CLP;0;0026-01-01\n"
    (issue,) = services.csv.preview(CsvKind.ACCOUNTS, text).issues
    assert "no parece correcta" in issue.message


def test_what_is_already_stored_can_still_be_read(services, uow, income) -> None:
    """Version 0.5.0 accepted any date."""
    saved = services.movements.create(income)
    uow.movements.rows[saved.id].occurred_on = date(26, 1, 1)
    assert services.movements.search().items[0].occurred_on == date(26, 1, 1)
    services.movements.delete(saved.id)
    services.movements.restore(saved.id)
