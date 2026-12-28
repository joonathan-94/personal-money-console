from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from money_console.application import (
    AccountInput,
    AppServices,
    ConfirmInput,
    MovementInput,
    PlanInput,
    RecurringInput,
)
from money_console.application.errors import ConflictError
from money_console.domain.enums import (
    AccountType,
    CurrencyUnit,
    Frequency,
    KakeiboGroup,
    MovementKind,
    RecurringKind,
)
from money_console.domain.money import Money
from money_console.domain.monthly_plan import MonthlyPlan
from money_console.domain.period import Period, business_today
from money_console.infrastructure.unit_of_work import SqlAlchemyUnitOfWork

pytestmark = pytest.mark.integration

CURRENT = Period.current()
PLAN = PlanInput(Decimal(1_000_000), Decimal(100_000))


@pytest.fixture
def services(session_factory) -> AppServices:
    return AppServices.build(lambda: SqlAlchemyUnitOfWork(session_factory), None)


def test_plan_life_cycle_is_audited(session_factory, services) -> None:
    services.plans.save(CURRENT, PLAN)
    services.plans.save(CURRENT, PlanInput(Decimal("900.5"), Decimal(0), CurrencyUnit.USD))
    services.plans.save(CURRENT.shift(-13), PLAN)
    with SqlAlchemyUnitOfWork(session_factory) as uow:
        assert set(uow.plans.find([CURRENT, CURRENT.shift(-1)])) == {CURRENT}
        assert uow.plans.get_last_before(CURRENT).period == CURRENT.shift(-13)
        assert uow.plans.get_last_before(CURRENT.shift(1)).expected_income == Money(
            Decimal("900.50"), CurrencyUnit.USD
        )
        assert uow.plans.get_last_before(CURRENT.shift(-13)) is None
    services.plans.delete(CURRENT)
    assert services.plans.get_period(CURRENT).plan is None
    with session_factory() as session:
        events = session.scalars(
            text("SELECT action FROM audit_events WHERE entity_type = 'MonthlyPlan' ORDER BY id")
        ).all()
    assert events == ["CREATE", "UPDATE", "CREATE", "DELETE"]


def test_the_database_keeps_the_rules(session_factory, services) -> None:
    services.plans.save(CURRENT, PLAN)
    amount = Money(Decimal(5), CurrencyUnit.CLP)
    with pytest.raises(ConflictError), SqlAlchemyUnitOfWork(session_factory) as uow:
        uow.plans.save(MonthlyPlan(CURRENT, amount, amount))
    for change in (
        "UPDATE monthly_plans SET expected_income = 0, savings_target = 0",
        "UPDATE monthly_plans SET savings_target = -1",
        "UPDATE monthly_plans SET savings_target = expected_income + 1",
        "UPDATE monthly_plans SET savings_target = 0.5",
        "UPDATE monthly_plans SET currency = 'EUR'",
        "UPDATE monthly_plans SET period = '2026-13'",
    ):
        with session_factory() as session, pytest.raises(IntegrityError):
            session.execute(text(change))


def test_only_confirmed_expenses_in_force_are_fixed(session_factory, services) -> None:
    today = business_today()
    bank, savings = (
        services.accounts.create(
            AccountInput(name, AccountType.SAVINGS, CurrencyUnit.CLP, Decimal(0), date(2026, 1, 1))
        ).id
        for name in ("Banco", "Ahorro")
    )
    home = services.categories.create("Vivienda", KakeiboGroup.SURVIVAL).id

    def confirm(name: str, kind: RecurringKind, day: date = today) -> None:
        item = services.recurring.create(
            RecurringInput(
                name,
                kind,
                Decimal(1_000),
                bank,
                Frequency.YEARLY,
                today,
                to_account_id=savings if kind is RecurringKind.TRANSFER else None,
                category_id=home if kind is RecurringKind.EXPENSE else None,
            )
        )
        services.recurring.confirm(item, today, ConfirmInput(Decimal(1_500), day))

    confirm("Seguro", RecurringKind.EXPENSE)
    confirm("Mes pasado", RecurringKind.EXPENSE, CURRENT.shift(-1).end)
    confirm("Sueldo", RecurringKind.INCOME)
    confirm("Al ahorro", RecurringKind.TRANSFER)
    confirm("Borrado", RecurringKind.EXPENSE)
    services.movements.delete(
        next(m.id for m in services.movements.search().items if m.description == "Borrado")
    )
    services.movements.create(
        MovementInput(bank, MovementKind.EXPENSE, Decimal(700), today, category_id=home)
    )
    services.plans.save(CURRENT, PLAN)
    page = services.plans.get_period(CURRENT)
    assert [(f.name, f.amount.amount, f.is_paid) for f in page.fixed] == [("Seguro", 1_500, True)]
    assert (page.plan.fixed.amount, page.plan.spent.amount) == (1_500, 700)
    assert services.dashboard.get().plan == page.plan
