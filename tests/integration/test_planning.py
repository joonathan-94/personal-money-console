from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import text
from sqlalchemy.orm import Session, sessionmaker

from money_console.application import (
    AccountInput,
    AllocationInput,
    AppServices,
    BudgetInput,
    GoalInput,
    MovementInput,
    TransferInput,
)
from money_console.application.errors import ConflictError
from money_console.domain.budget import Budget
from money_console.domain.enums import (
    AccountType,
    AllocationDirection,
    CurrencyUnit,
    GoalStatus,
    KakeiboGroup,
    MovementKind,
)
from money_console.domain.money import Money
from money_console.domain.period import Period
from money_console.infrastructure.models import Base
from money_console.infrastructure.unit_of_work import SqlAlchemyUnitOfWork

pytestmark = pytest.mark.integration

PERIOD = Period(2026, 2)
DAY = date(2026, 2, 10)


@pytest.fixture
def services(session_factory: sessionmaker[Session]) -> AppServices:
    return AppServices.build(lambda: SqlAlchemyUnitOfWork(session_factory), None)


def _account(services: AppServices, name: str, currency: CurrencyUnit = CurrencyUnit.CLP) -> int:
    return services.accounts.create(
        AccountInput(name, AccountType.SAVINGS, currency, Decimal(0), date(2026, 1, 1))
    ).id


def _actions(session_factory: sessionmaker[Session], entity_type: str) -> list[str]:
    with session_factory() as session:
        return list(
            session.scalars(
                text("SELECT action FROM audit_events WHERE entity_type = :type ORDER BY id"),
                {"type": entity_type},
            )
        )


def test_models_match_the_migrated_schema(integration_engine) -> None:
    with integration_engine.connect() as connection:
        context = MigrationContext.configure(connection, opts={"compare_type": True})
        assert compare_metadata(context, Base.metadata) == []


def test_budget_life_cycle(session_factory, services) -> None:
    pesos, dollars = _account(services, "Pesos"), _account(services, "USD", CurrencyUnit.USD)
    category = services.categories.create("Café", KakeiboGroup.OPTIONAL).id
    services.rates.register_manual(CurrencyUnit.USD, Decimal("950.5"), date(2026, 2, 1))
    for account_id, amount, day in (
        (pesos, 1000, PERIOD.start),
        (pesos, 500, PERIOD.start),
        (pesos, 200, PERIOD.end),
        (dollars, 2, DAY),
        (pesos, 9999, PERIOD.shift(1).start),
    ):
        services.movements.create(
            MovementInput(
                account_id, MovementKind.EXPENSE, Decimal(amount), day, category_id=category
            )
        )
    services.budgets.create(BudgetInput(PERIOD, Decimal(4000), category_id=category))
    services.budgets.create(
        BudgetInput(PERIOD, Decimal("5.5"), CurrencyUnit.USD, kakeibo_group=KakeiboGroup.OPTIONAL)
    )

    def actuals() -> list[str]:
        return [str(budget.actual) for budget in services.budgets.get_period(PERIOD).budgets]

    # Each day is converted on its own: $1.500 = USD 1,58 and $200 = USD 0,21.
    assert actuals() == ["USD 3,79", "$3.601"]
    services.budgets.close_period(PERIOD)
    services.movements.delete(services.movements.search().items[-1].id)
    assert actuals() == ["USD 3,79", "$3.601"]
    services.budgets.reopen_period(PERIOD)
    assert actuals() != ["USD 3,79", "$3.601"]

    services.budgets.delete(services.budgets.get_period(PERIOD).budgets[0].id)
    assert _actions(session_factory, "Budget") == [
        *["CREATE"] * 2,
        *["UPDATE"] * 2,
        *["RESTORE"] * 2,
        "DELETE",
    ]


def test_database_rejects_a_repeated_budget(session_factory, services) -> None:
    services.budgets.create(BudgetInput(PERIOD, Decimal(1), kakeibo_group=KakeiboGroup.EXTRA))
    with pytest.raises(ConflictError), SqlAlchemyUnitOfWork(session_factory) as uow:
        uow.budgets.save(
            Budget(PERIOD, Money(Decimal(2), CurrencyUnit.CLP), kakeibo_group=KakeiboGroup.EXTRA)
        )


def test_goal_life_cycle_does_not_change_balances(session_factory, services) -> None:
    bank, savings = _account(services, "Banco"), _account(services, "Ahorro")
    data = TransferInput(bank, savings, Decimal(600), DAY)
    transfer = services.transfers.create(data)
    before = services.accounts.list_all()
    goal = services.goals.create(
        GoalInput("Viaje", Decimal(500), CurrencyUnit.CLP, date(2026, 12, 1), savings)
    )
    contribution = AllocationDirection.CONTRIBUTION
    movement = services.goals.list_linkable_movements(goal.id, contribution)[0]
    goal = services.goals.allocate(
        goal.id, AllocationInput(contribution, Decimal(500), None, movement.id, "Primer aporte")
    )
    assert goal.status is GoalStatus.ACHIEVED
    assert services.goals.list_all() == (goal,)
    assert services.accounts.list_all() == before

    audited = _actions(session_factory, "Transfer")
    with pytest.raises(ConflictError):
        services.transfers.update(transfer.id, TransferInput(bank, savings, Decimal(499), DAY))
    assert services.transfers.get(transfer.id) == transfer
    assert _actions(session_factory, "Transfer") == audited

    services.transfers.delete(transfer.id)
    deleted = services.goals.list_all()[0]
    assert (deleted.saved.amount, deleted.status) == (0, GoalStatus.ACTIVE)
    services.transfers.restore(transfer.id)
    assert services.goals.list_all() == (goal,)

    services.goals.remove_allocation(goal.allocations[0].id)
    services.goals.archive(goal.id)
    assert services.goals.list_all() == ()
    assert _actions(session_factory, "GoalAllocation") == [
        "CREATE",
        "SOFT_DELETE",
        "RESTORE",
        "SOFT_DELETE",
    ]
    assert _actions(session_factory, "SavingsGoal")[-1] == "ARCHIVE"
