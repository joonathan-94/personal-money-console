from __future__ import annotations

from dataclasses import replace
from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session, sessionmaker

from money_console.application import (
    AccountInput,
    AllocationInput,
    AppServices,
    BudgetInput,
    ConfirmInput,
    GoalInput,
    MovementInput,
    PlanInput,
    RecurringInput,
    ReviewInput,
    TransferInput,
)
from money_console.application import activity_service as activity_module
from money_console.application.ports import ActivityFilter, ActivityRecord
from money_console.domain.enums import (
    AccountType,
    AllocationDirection,
    AuditAction,
    CurrencyUnit,
    Frequency,
    KakeiboGroup,
    MovementKind,
    RecurringKind,
)
from money_console.domain.period import Period
from money_console.infrastructure.unit_of_work import SqlAlchemyUnitOfWork

pytestmark = pytest.mark.integration

DAY = date(2026, 3, 10)


@pytest.fixture
def services(session_factory: sessionmaker[Session]) -> AppServices:
    return AppServices.build(lambda: SqlAlchemyUnitOfWork(session_factory), None)


@pytest.fixture
def accounts(services) -> tuple[int, int]:
    return tuple(
        services.accounts.create(
            AccountInput(name, AccountType.CHECKING, CurrencyUnit.CLP, Decimal(5000), DAY)
        ).id
        for name in ("Banco", "Billetera")
    )


def _events(services: AppServices, *types: str, **criteria: object) -> list[ActivityRecord]:
    return list(services.activity.list_page(ActivityFilter(types, **criteria)).records)


def _changes(record: ActivityRecord) -> dict[str, tuple[str | None, str | None]]:
    return {change.field: (change.before, change.after) for change in record.changes}


def test_an_edit_keeps_the_values_before_and_after(services, accounts) -> None:
    food = services.categories.create("Comida", KakeiboGroup.SURVIVAL).id
    fun = services.categories.create("Ocio", KakeiboGroup.OPTIONAL).id
    data = MovementInput(accounts[0], MovementKind.EXPENSE, Decimal(10000), DAY, "Feria", food)
    movement = services.movements.create(data)
    edited = replace(
        data, account_id=accounts[1], amount=Decimal(12500), category_id=fun, description=None
    )
    services.movements.update(movement.id, edited)
    services.movements.delete(movement.id)
    services.movements.restore(movement.id)

    restored, deleted, updated, created = _events(services, "Movement", entity_id=movement.id)
    assert [r.action for r in (created, updated, deleted, restored)] == [
        AuditAction.CREATE,
        AuditAction.UPDATE,
        AuditAction.SOFT_DELETE,
        AuditAction.RESTORE,
    ]
    assert _changes(updated) == {
        "account_id": ("Banco", "Billetera"),
        "amount": ("$10.000", "$12.500"),
        "category_id": ("Comida", "Ocio"),
        "description": ("Feria", None),
    }
    assert not created.changes and not deleted.changes and not restored.changes
    # Without a description, the category tells which one it is.
    assert (created.subject.name, str(created.subject.amount)) == ("Ocio", "$12.500")


def test_saving_without_changes_leaves_no_detail(services, accounts) -> None:
    same = AccountInput("Banco", AccountType.CHECKING, CurrencyUnit.CLP, Decimal(5000), DAY)
    services.accounts.update(accounts[0], same)
    services.accounts.update(
        accounts[0], replace(same, name="Mi banco", account_type=AccountType.SAVINGS)
    )
    newest, *others = _events(services, "Account", entity_id=accounts[0])
    assert _changes(newest) == {
        "name": ("Banco", "Mi banco"),
        "account_type": ("CHECKING", "SAVINGS"),
    }
    assert not any(record.changes for record in others)


def test_a_transfer_is_told_once(services, accounts) -> None:
    transfer = services.transfers.create(
        TransferInput(accounts[0], accounts[1], Decimal(3000), DAY)
    )
    assert [record.entity_type for record in _events(services)] == [
        "Transfer",
        "Account",
        "Account",
    ]
    (record,) = _events(services, "Transfer", entity_id=transfer.id)
    assert (record.subject.name, record.subject.day) == ("Banco → Billetera", "2026-03-10")


def test_what_no_longer_exists_keeps_its_last_values(session_factory, services) -> None:
    services.budgets.create(
        BudgetInput(Period(2026, 3), Decimal(40000), kakeibo_group=KakeiboGroup.CULTURE)
    )
    (created,) = _events(services, "Budget")
    assert (created.subject.kind, created.subject.day) == ("CULTURE", "2026-03")
    with session_factory() as session:
        budget_id = session.scalar(text("SELECT id FROM budgets"))
    services.budgets.delete(budget_id)
    deleted, created = _events(services, "Budget")
    assert deleted.subject is None and created.subject is None
    assert _changes(deleted) == {
        "planned_amount": ("$40.000", None),
        "kakeibo_group": ("CULTURE", None),
        "status": ("OPEN", None),
    }


def test_reflections_are_never_copied_to_the_history(services) -> None:
    period, answers = Period(2026, 2), ReviewInput(DAY, summary="Texto privado")
    services.reviews.save(period, answers)
    services.reviews.save(period, replace(answers, summary="Otro secreto"))
    services.reviews.delete(period)
    deleted, updated, _created = _events(services, "KakeiboReview")
    assert [(c.field, c.before, c.after, c.is_private) for c in updated.changes] == [
        ("summary", None, None, True)
    ]
    assert "summary" not in _changes(deleted)


def test_every_kind_of_record_has_a_name(services, accounts) -> None:
    category = services.categories.create("Comida", KakeiboGroup.SURVIVAL).id
    services.tags.create("viaje")
    services.budgets.create(BudgetInput(Period(2026, 3), Decimal(9000), category_id=category))
    goal = services.goals.create(GoalInput("Viaje", Decimal(90000), CurrencyUnit.CLP))
    services.goals.allocate(
        goal.id, AllocationInput(AllocationDirection.CONTRIBUTION, Decimal(500), DAY)
    )
    item_id = services.recurring.create(
        RecurringInput(
            "Arriendo",
            RecurringKind.EXPENSE,
            Decimal(700),
            accounts[0],
            Frequency.MONTHLY,
            DAY,
            category_id=category,
        )
    )
    services.recurring.confirm(item_id, DAY, ConfirmInput(Decimal(700), DAY))
    services.plans.save(Period(2026, 3), PlanInput(Decimal(8000), Decimal(100)))
    services.rates.register_manual(CurrencyUnit.UF, Decimal("38000.55"), DAY)

    subjects = {record.entity_type: record.subject for record in _events(services)}
    assert subjects["Tag"].name == "viaje"
    assert subjects["Budget"].name == "Comida"
    assert (subjects["GoalAllocation"].name, subjects["GoalAllocation"].kind) == (
        "Viaje",
        "CONTRIBUTION",
    )
    assert (subjects["RecurringDate"].name, subjects["RecurringDate"].kind) == (
        "Arriendo",
        "CONFIRMED",
    )
    assert str(subjects["MonthlyPlan"].amount) == "$8.000"
    assert subjects["ExchangeRate"].kind.startswith("38000.55")
    assert all(subjects.values())


def test_pages_and_filters(services, monkeypatch) -> None:
    monkeypatch.setattr(activity_module, "ACTIVITY_PAGE", 2)
    tags = [services.tags.create(name).id for name in ("uno", "dos", "tres")]
    services.tags.deactivate(tags[0])
    first = services.activity.list_page(ActivityFilter())
    assert [r.action.value for r in first.records] == ["DEACTIVATE", "CREATE"] and first.has_more
    last = services.activity.list_page(ActivityFilter(), offset=2)
    assert [r.subject.name for r in last.records] == ["dos", "uno"] and not last.has_more
    created = services.activity.list_page(ActivityFilter(actions=(AuditAction.DEACTIVATE,)))
    assert [r.subject.name for r in created.records] == ["uno"]
