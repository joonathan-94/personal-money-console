"""What the suggestions and the questions before saving read and leave in PostgreSQL."""

from __future__ import annotations

from dataclasses import replace
from datetime import date, timedelta
from decimal import Decimal

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from money_console.application import (
    AccountInput,
    AppServices,
    ConfirmInput,
    MovementInput,
    RecurringInput,
    TransferInput,
)
from money_console.application.errors import NeedsConfirmationError
from money_console.application.ports import MovementFilter
from money_console.domain.enums import (
    AccountType,
    CurrencyUnit,
    Frequency,
    KakeiboGroup,
    MovementKind,
    RecurringKind,
)
from money_console.domain.period import business_today
from money_console.infrastructure.models import AuditEvent, Movement, RecurringDate
from money_console.infrastructure.unit_of_work import SqlAlchemyUnitOfWork

pytestmark = pytest.mark.integration

TODAY = business_today()


@pytest.fixture
def services(session_factory: sessionmaker[Session]) -> AppServices:
    return AppServices.build(lambda: SqlAlchemyUnitOfWork(session_factory), None)


@pytest.fixture
def coffee(services) -> MovementInput:
    account = services.accounts.create(
        AccountInput("Efectivo", AccountType.CASH, CurrencyUnit.CLP, Decimal(0), date(2020, 1, 1))
    )
    category = services.categories.create("Cafetería", KakeiboGroup.OPTIONAL)
    return MovementInput(
        account.id, MovementKind.EXPENSE, Decimal(2500), TODAY, "Café", category.id
    )


def test_the_past_comes_from_the_newest_and_without_fees(session_factory, services, coffee) -> None:
    def spend(days_ago: int, amount: int, description: str | None) -> int:
        day = TODAY - timedelta(days=days_ago)
        data = replace(coffee, occurred_on=day, amount=Decimal(amount), description=description)
        return services.movements.create(data).id

    old, first, second = (spend(9, 100, "Café"), spend(2, 200, None), spend(2, 300, "Té"))
    services.movements.delete(spend(1, 400, "Eliminado"))
    bank = services.accounts.create(
        AccountInput("Banco", AccountType.CHECKING, CurrencyUnit.CLP, Decimal(0), date(2020, 1, 1))
    )
    services.transfers.create(
        TransferInput(
            coffee.account_id,
            bank.id,
            Decimal(900),
            TODAY,
            fee_amount=Decimal(50),
            fee_category_id=coffee.category_id,
        )
    )

    def amounts(**options: object) -> list[int]:
        with SqlAlchemyUnitOfWork(session_factory) as uow:
            expenses = MovementFilter(kind=MovementKind.EXPENSE)
            return [int(m.amount) for m in uow.movements.list_past(expenses, **options)]

    assert amounts() == [300, 200, 100]
    assert amounts(described=True) == [300, 100]
    assert amounts(limit=2) == [300, 200]
    assert amounts(excluded_id=second) == [200, 100] and old < first < second


def test_the_history_completes_the_form(services, coffee) -> None:
    for week in range(1, 4):
        services.movements.create(replace(coffee, occurred_on=TODAY - timedelta(weeks=week)))
    habits = services.movements.get_habits(
        MovementKind.EXPENSE, accounts=[coffee.account_id], categories=[coffee.category_id]
    )
    proposal = habits.recall("cafe")
    assert (proposal.account_id, proposal.category_id) == (coffee.account_id, coffee.category_id)
    assert str(proposal.amount) == "$2.500"


def test_a_question_leaves_nothing_behind(session_factory, services, coffee) -> None:
    def count() -> tuple[int, int, int]:
        with session_factory() as session:
            return tuple(
                session.scalar(select(func.count()).select_from(table))
                for table in (Movement, AuditEvent, RecurringDate)
            )

    services.movements.create(coffee)
    other = services.movements.create(replace(coffee, amount=Decimal(9000))).id
    before = count()
    with pytest.raises(NeedsConfirmationError, match="Ya registraste «Café» por"):
        services.movements.create(coffee, ask=True)
    with pytest.raises(NeedsConfirmationError):
        services.movements.update(other, coffee, ask=True)
    assert count() == before
    assert services.movements.get(other).amount.amount == 9000

    item = RecurringInput(
        "Café",
        RecurringKind.EXPENSE,
        Decimal(9000),
        coffee.account_id,
        Frequency.MONTHLY,
        TODAY,
        category_id=coffee.category_id,
    )
    item_id = services.recurring.create(item)
    before = count()
    with pytest.raises(NeedsConfirmationError):
        services.recurring.confirm(item_id, TODAY, ConfirmInput(Decimal(9000), TODAY), ask=True)
    assert count() == before
