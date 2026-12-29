from __future__ import annotations

from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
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
from money_console.application.csv_service import CsvKind
from money_console.application.ports import ActivityFilter, ActivityRecord
from money_console.domain.enums import (
    AccountType,
    AllocationDirection,
    AuditAction,
    CurrencyUnit,
    Frequency,
    KakeiboGroup,
    MovementDirection,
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


def _kept(record: ActivityRecord) -> dict[str, str | None]:
    """Return what the record said and did not change."""
    return {field.field: field.after for field in record.fields if not field.is_change}


@pytest.fixture
def spend(services, accounts) -> MovementInput:
    food = services.categories.create("Comida", KakeiboGroup.SURVIVAL).id
    return MovementInput(accounts[0], MovementKind.EXPENSE, Decimal(10000), DAY, "Feria", food)


def test_every_event_tells_the_whole_record(services, accounts, spend) -> None:
    fun = services.categories.create("Ocio", KakeiboGroup.OPTIONAL).id
    movement = services.movements.create(spend)
    edited = replace(
        spend, account_id=accounts[1], amount=Decimal(12500), category_id=fun, description=None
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
    first = {
        "account_id": "Banco",
        "amount": "$10.000",
        "category_id": "Comida",
        "description": "Feria",
        "kind": "EXPENSE",
        "occurred_on": "2026-03-10",
    }
    assert _changes(created) == {field: (None, value) for field, value in first.items()}
    assert _changes(updated) == {
        "account_id": ("Banco", "Billetera"),
        "amount": ("$10.000", "$12.500"),
        "category_id": ("Comida", "Ocio"),
        "description": ("Feria", None),
    }
    assert _kept(updated) == {"kind": "EXPENSE", "occurred_on": "2026-03-10"}
    last = {
        "account_id": "Billetera",
        "amount": "$12.500",
        "category_id": "Ocio",
        "kind": "EXPENSE",
        "occurred_on": "2026-03-10",
    }
    assert _kept(deleted) == _kept(restored) == last
    assert not deleted.changes and not restored.changes
    # What each event says does not depend on how the record is now.
    assert not any(record.is_from_now for record in (created, updated, deleted, restored))


def test_tags_are_part_of_their_movement(services, spend) -> None:
    trip, fair = (services.tags.create(name).id for name in ("viaje", "feria"))
    movement = services.movements.create(replace(spend, tag_ids=frozenset([trip, fair])))
    services.movements.update(movement.id, replace(spend, tag_ids=frozenset([trip])))
    services.movements.delete(movement.id)
    deleted, updated, created = _events(services, "Movement")
    assert _changes(created)["tags"] == (None, "feria, viaje")
    assert _changes(updated) == {"tags": ("feria, viaje", "viaje")}
    assert _kept(deleted)["tags"] == "viaje"


def test_an_adjustment_says_what_it_did_to_the_balance(services, accounts) -> None:
    adjustment = MovementInput(
        accounts[0],
        MovementKind.ADJUSTMENT,
        Decimal(10),
        DAY,
        direction=MovementDirection.OUTFLOW,
    )
    movement = services.movements.create(adjustment)
    services.movements.update(movement.id, replace(adjustment, direction=MovementDirection.INFLOW))
    updated, created = _events(services, "Movement")
    assert _changes(updated) == {"direction": ("OUTFLOW", "INFLOW")}
    assert _changes(created)["direction"] == (None, "OUTFLOW")


def test_saving_without_changes_is_not_an_event(services, accounts, spend) -> None:
    tag = services.tags.create("viaje").id
    spend = replace(spend, tag_ids=frozenset([tag]))
    movement = services.movements.create(spend)
    before = services.activity.count_by_action(ActivityFilter())
    services.movements.update(movement.id, spend)
    same = AccountInput("Banco", AccountType.CHECKING, CurrencyUnit.CLP, Decimal(5000), DAY)
    services.accounts.update(accounts[0], same)
    assert services.activity.count_by_action(ActivityFilter()) == before

    services.accounts.update(
        accounts[0], replace(same, name="Mi banco", account_type=AccountType.SAVINGS)
    )
    newest, created = _events(services, "Account", entity_id=accounts[0])
    assert _changes(newest) == {
        "name": ("Banco", "Mi banco"),
        "account_type": ("CHECKING", "SAVINGS"),
    }
    assert _changes(created)["name"] == (None, "Banco")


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
    assert _changes(record) == {
        "from_account_id": (None, "Banco"),
        "to_account_id": (None, "Billetera"),
        "source_amount": (None, "$3.000"),
        "destination_amount": (None, "$3.000"),
        "occurred_on": (None, "2026-03-10"),
    }


def test_the_history_of_a_transfer_includes_its_fee(services, accounts, spend) -> None:
    data = TransferInput(
        accounts[0],
        accounts[1],
        Decimal(3000),
        DAY,
        fee_amount=Decimal(100),
        fee_category_id=spend.category_id,
    )
    transfer = services.transfers.create(data)
    services.transfers.update(transfer.id, replace(data, fee_amount=Decimal(250)))
    newest, *_others = found = _events(services, "Transfer", entity_id=transfer.id)
    assert sorted(record.entity_type for record in found) == ["Movement", "Movement", "Transfer"]
    assert _changes(newest) == {"amount": ("$100", "$250")}


def test_what_no_longer_exists_keeps_its_last_values(session_factory, services) -> None:
    services.budgets.create(
        BudgetInput(Period(2026, 3), Decimal(40000), kakeibo_group=KakeiboGroup.CULTURE)
    )
    with session_factory() as session:
        budget_id = session.scalar(text("SELECT id FROM budgets"))
    services.budgets.delete(budget_id)
    deleted, created = _events(services, "Budget")
    values = {
        "period": "2026-03",
        "planned_amount": "$40.000",
        "kakeibo_group": "CULTURE",
        "status": "OPEN",
    }
    assert _changes(created) == {field: (None, value) for field, value in values.items()}
    assert _changes(deleted) == {field: (value, None) for field, value in values.items()}


def test_reflections_are_never_copied_to_the_history(session_factory, services) -> None:
    period, answers = Period(2026, 2), ReviewInput(DAY, summary="Texto privado")
    services.reviews.save(period, answers)
    services.reviews.save(period, replace(answers, summary="Otro secreto"))
    services.reviews.delete(period)
    _deleted, updated, _created = _events(services, "KakeiboReview")
    assert [(c.field, c.before, c.after, c.is_private) for c in updated.changes] == [
        ("summary", None, None, True)
    ]
    with session_factory() as session:
        written = session.scalar(
            text("SELECT string_agg(audit_events::text, '') FROM audit_events")
        )
    assert "privado" not in written and "secreto" not in written


def test_every_kind_of_record_can_be_recognized(services, accounts, spend) -> None:
    services.tags.create("viaje")
    services.budgets.create(
        BudgetInput(Period(2026, 3), Decimal(9000), category_id=spend.category_id)
    )
    goal = services.goals.create(GoalInput("Viaje", Decimal("900.5"), CurrencyUnit.USD))
    services.goals.allocate(
        goal.id, AllocationInput(AllocationDirection.CONTRIBUTION, Decimal("20.5"), DAY)
    )
    item_id = services.recurring.create(
        RecurringInput(
            "Arriendo",
            RecurringKind.EXPENSE,
            Decimal(700),
            accounts[0],
            Frequency.MONTHLY,
            DAY,
            category_id=spend.category_id,
        )
    )
    services.recurring.confirm(item_id, DAY, ConfirmInput(Decimal(700), DAY))
    services.plans.save(Period(2026, 3), PlanInput(Decimal(8000), Decimal(100)))
    services.rates.register_manual(CurrencyUnit.UF, Decimal("38000.55"), DAY)

    said = {
        record.entity_type: {field.field: field.after for field in record.fields}
        for record in _events(services)
    }
    assert said["Tag"]["name"] == "viaje"
    assert (said["Budget"]["category_id"], said["Budget"]["planned_amount"]) == ("Comida", "$9.000")
    # What is set aside for a goal is in the currency of the goal.
    assert said["GoalAllocation"] == {
        "goal_id": "Viaje",
        "direction": "CONTRIBUTION",
        "amount": "USD 20,50",
        "occurred_on": "2026-03-10",
    }
    assert said["RecurringDate"] == {
        "item_id": "Arriendo",
        "due_on": "2026-03-10",
        "status": "CONFIRMED",
    }
    assert said["RecurringItem"]["frequency"] == "MONTHLY"
    assert (said["MonthlyPlan"]["period"], said["MonthlyPlan"]["expected_income"]) == (
        "2026-03",
        "$8.000",
    )
    assert (said["ExchangeRate"]["rate_type"], said["ExchangeRate"]["value_clp"]) == (
        "UF",
        "38000,55",
    )


def test_what_is_imported_keeps_its_values_too(services, spend) -> None:
    services.tags.create("feria")
    services.csv.import_text(
        CsvKind.MOVEMENTS,
        "fecha;tipo;cuenta;monto;categoria;descripcion;etiquetas\n"
        "2026-03-11;Gasto;Banco;1500;Comida;Pan;feria\n"
        "2026-03-12;Ingreso;Banco;9000;;Sueldo;\n",
    )
    income, bread = _events(services, "Movement")
    assert bread.action is AuditAction.IMPORT
    assert _changes(bread) == {
        "account_id": (None, "Banco"),
        "amount": (None, "$1.500"),
        "category_id": (None, "Comida"),
        "description": (None, "Pan"),
        "kind": (None, "EXPENSE"),
        "occurred_on": (None, "2026-03-11"),
        "tags": (None, "feria"),
    }
    assert "tags" not in _changes(income) and "category_id" not in _changes(income)


def test_the_oldest_events_are_completed_with_the_present(session_factory, services, spend) -> None:
    """The first versions kept nothing, and then only what changed."""
    movement = services.movements.create(spend)
    services.movements.update(movement.id, replace(spend, amount=Decimal(12500)))
    services.movements.update(
        movement.id, replace(spend, amount=Decimal(12500), description="Verdulería")
    )
    with session_factory() as session:
        session.execute(text("UPDATE audit_events SET changes = NULL WHERE action = 'CREATE'"))
        session.execute(
            text(
                "UPDATE audit_events SET changes = jsonb_build_object('amount', changes->'amount') "
                "WHERE changes->'amount'->>0 <> changes->'amount'->>1"
            )
        )
        session.commit()
    renamed, updated, created = _events(services, "Movement")
    assert _changes(updated) == {"amount": ("$10.000", "$12.500")}
    assert _kept(updated)["description"] == "Verdulería" and updated.is_from_now
    assert not created.changes and created.is_from_now
    assert (_kept(created)["description"], _kept(created)["amount"]) == ("Verdulería", "$12.500")
    assert _changes(renamed) == {"description": ("Feria", "Verdulería")}
    assert not renamed.is_from_now

    # What is shown is what is found. A backup restores the lack of values as a null of JSON.
    with session_factory() as session:
        session.execute(text("UPDATE audit_events SET changes = 'null' WHERE changes IS NULL"))
        session.commit()
    everything = [renamed, updated, created]
    for looked_for in ("verduleria", "comida banco", "12.500"):
        assert _events(services, "Movement", search_text=looked_for) == everything
    assert _events(services, "Movement", search_text="10.000") == [updated]


def test_pages_filters_and_counts(session_factory, services, monkeypatch) -> None:
    monkeypatch.setattr(activity_module, "ACTIVITY_PAGE", 2)
    tags = [services.tags.create(name).id for name in ("uno", "dos", "tres")]
    services.tags.deactivate(tags[0])

    def names(criteria: ActivityFilter, offset: int = 0) -> list[str | None]:
        page = services.activity.list_page(criteria, offset=offset)
        assert page.has_more is (offset == 0 and len(page.records) == 2)
        return [{f.field: f.after for f in record.fields}["name"] for record in page.records]

    assert names(ActivityFilter()) == ["uno", "tres"]
    assert names(ActivityFilter(), 2) == ["dos", "uno"]
    disabled = ActivityFilter(actions=(AuditAction.DEACTIVATE,))
    assert names(disabled) == ["uno"]
    # The buttons say how much there is behind the other actions too.
    counts = {AuditAction.CREATE: 3, AuditAction.DEACTIVATE: 1}
    assert services.activity.count_by_action(disabled) == counts
    with session_factory() as session:
        session.execute(
            text(
                "UPDATE audit_events SET occurred_at = occurred_at - interval '9 days' "
                "WHERE action = 'CREATE'"
            )
        )
        session.commit()
    this_week = ActivityFilter(since=datetime.now(UTC) - timedelta(days=7))
    assert names(this_week) == ["uno"]
    assert services.activity.count_by_action(this_week) == {AuditAction.DEACTIVATE: 1}


def test_the_history_is_searched_as_people_remember(services, accounts, spend) -> None:
    movement = services.movements.create(replace(spend, description="Almacén de Ñuñoa"))
    services.movements.update(movement.id, replace(spend, description="Pan"))
    services.movements.create(replace(spend, account_id=accounts[1], amount=Decimal(12500)))

    def found(text: str) -> int:
        criteria = ActivityFilter(("Movement",), search_text=text)
        records = services.activity.list_page(criteria).records
        assert sum(services.activity.count_by_action(criteria).values()) == len(records)
        return len(records)

    # What each event says, before or after it and whatever the accents.
    assert found("almacen nunoa") == 2 and found("pan") == 1
    assert found("billetera") == 1 and found("feria comida") == 1
    assert found("12500") == found("12.500") == found("$12.500") == 1
    # The codes and the names of the fields are not what the user reads.
    assert found("expense") == found("amount") == found("nada") == 0
