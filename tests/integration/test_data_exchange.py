from __future__ import annotations

import json
from collections.abc import Callable
from datetime import date, timedelta
from decimal import Decimal

import pytest
from sqlalchemy import text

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
from money_console.application.csv_service import CsvKind
from money_console.application.errors import ImportValidationError
from money_console.domain.enums import (
    AccountType,
    AllocationDirection,
    CurrencyUnit,
    Frequency,
    KakeiboGroup,
    MovementKind,
    RecurringKind,
)
from money_console.domain.period import Period, business_today
from money_console.infrastructure.unit_of_work import SqlAlchemyUnitOfWork

pytestmark = pytest.mark.integration

DAY = date(2026, 2, 10)


@pytest.fixture
def services(session_factory) -> AppServices:
    return AppServices.build(lambda: SqlAlchemyUnitOfWork(session_factory), None)


@pytest.fixture
def data(services) -> dict[str, int]:
    """Something in every table, including deleted, inactive and closed records."""

    def account(name: str, currency=CurrencyUnit.CLP, account_type=AccountType.SAVINGS) -> int:
        return services.accounts.create(
            AccountInput(name, account_type, currency, Decimal(1000), date(2026, 1, 1))
        ).id

    unused, pesos, dollars = account("Vieja"), account("Pesos"), account("USD", CurrencyUnit.USD)
    services.accounts.deactivate(unused)
    food = services.categories.create("Comida", KakeiboGroup.SURVIVAL).id
    tag = services.tags.create("feria").id
    for value in (900, 950):  # Same date: the last one recorded is the effective one.
        services.rates.register_manual(CurrencyUnit.USD, Decimal(value), date(2026, 1, 1))
    services.transfers.create(
        TransferInput(
            pesos, dollars, Decimal(95_000), DAY, fee_amount=Decimal(500), fee_category_id=food
        )
    )

    def movement(kind, amount, category=None, tags=()) -> int:
        return services.movements.create(
            MovementInput(
                pesos, kind, Decimal(amount), DAY, "ñandú", category, tag_ids=frozenset(tags)
            )
        ).id

    income = movement(MovementKind.INCOME, 200_000)
    movement(MovementKind.EXPENSE, 1500, food, [tag])
    services.movements.delete(movement(MovementKind.EXPENSE, 7, food))
    period = Period(2026, 2)
    services.budgets.create(BudgetInput(period, Decimal(5000), category_id=food))
    services.budgets.close_period(period)
    goal = services.goals.create(
        GoalInput("Viaje", Decimal(50_000), CurrencyUnit.CLP, account_id=pesos)
    )
    services.goals.allocate(
        goal.id,
        AllocationInput(AllocationDirection.CONTRIBUTION, Decimal(20_000), DAY, movement_id=income),
    )
    services.reviews.save(period, ReviewInput(date(2026, 3, 1), summary="Bien"))
    services.plans.save(period, PlanInput(Decimal(900_000), Decimal(50_000)))
    first, monthly = business_today() - timedelta(days=40), Frequency.MONTHLY
    rent = services.recurring.create(
        RecurringInput(
            "Arriendo", RecurringKind.EXPENSE, Decimal(300), pesos, monthly, first, category_id=food
        )
    )
    saving = services.recurring.create(
        RecurringInput(
            "Ahorro",
            RecurringKind.TRANSFER,
            Decimal(9000),
            pesos,
            Frequency.WEEKLY,
            first,
            to_account_id=dollars,
        )
    )
    services.recurring.confirm(rent, first, ConfirmInput(Decimal(300), DAY))
    services.recurring.confirm(saving, first, ConfirmInput(Decimal(9000), DAY))
    services.recurring.skip(saving, first + timedelta(days=7))
    return {"pesos": pesos, "food": food}


def _tables(content: str, *, with_audit: bool = True) -> dict[str, list]:
    tables = json.loads(content)["data"]
    if not with_audit:
        del tables["audit_events"]
    return tables


def _clear(session_factory) -> None:
    with session_factory() as session:
        assert str(session.scalar(text("SELECT current_database()"))).endswith("_test")
        session.execute(text("TRUNCATE accounts, categories, tags, audit_events CASCADE"))
        session.execute(text("TRUNCATE exchange_rates CASCADE"))
        session.execute(
            text("TRUNCATE budgets, savings_goals, kakeibo_reviews, monthly_plans CASCADE")
        )
        session.commit()


def test_restoring_brings_everything_back(session_factory, services, data) -> None:
    backup = "".join(services.backups.create())
    original = _tables(backup)
    assert all(original.values()), "Every table must take part in this test."
    assert "account_id" not in original["movements"][0]
    balances = {a.name: a.balance for a in services.accounts.list_all()}
    recurring = services.recurring.get_page().upcoming

    _clear(session_factory)
    new_account = AccountInput("Otra", AccountType.CASH, CurrencyUnit.CLP, Decimal(0), DAY)
    services.accounts.create(new_account)
    copies: list[str] = []
    services.backups.restore(backup, lambda pieces: copies.append("".join(pieces)))
    assert [a["name"] for a in _tables(copies[0])["accounts"]] == ["Otra"]
    assert {a.name: a.balance for a in services.accounts.list_all()} == balances
    proposed = services.recurring.get_page().upcoming
    assert [(d.name, d.due_on) for d in proposed] == [(d.name, d.due_on) for d in recurring]

    # Restoring again leaves the same data, without duplicates (CA-07).
    result = services.backups.restore(backup, lambda pieces: copies.append("".join(pieces)))
    restored = _tables("".join(services.backups.create()))
    *events, last = restored.pop("audit_events")
    assert events == original.pop("audit_events")
    assert last["action"] == "RESTORE_BACKUP"
    assert restored == original
    assert result.info.counts["movements"] == 9

    # The ids generated from now on do not clash, and the latest rate is still the same.
    created = services.accounts.create(new_account)
    dollars = next(a.id for a in services.accounts.list_all() if a.name == "USD")
    transfer = services.transfers.create(TransferInput(created.id, dollars, Decimal(9500), DAY))
    assert transfer.destination_amount.amount == Decimal(10)


def test_a_backup_of_the_first_versions_can_still_be_restored(
    session_factory, services, data
) -> None:
    """Up to 0.5.0 nothing repeated, there were no plans and the cards had no dates."""
    added = ("recurring_items", "recurring_dates", "monthly_plans")
    content = json.loads("".join(services.backups.create()))
    for table in added:
        del content["data"][table]
    empty = (
        ("accounts", ("closing_day", "due_day", "credit_limit", "minimum_percent")),
        ("movements", ("installments",)),
    )
    for table, columns in empty:
        for row in content["data"][table]:
            assert [row.pop(column) for column in columns] == [None] * len(columns)
    content |= {"schema_version": 1, "app_version": "0.5.0"}
    balances = {a.name: a.balance for a in services.accounts.list_all()}

    result = services.backups.restore(json.dumps(content), "".join)
    assert all(result.info.counts[table] == 0 for table in added)
    assert services.recurring.get_page().items == ()
    assert {a.name: a.balance for a in services.accounts.list_all()} == balances
    restored = _tables("".join(services.backups.create()), with_audit=False)
    del content["data"]["audit_events"]
    for table in added:
        del restored[table]
    for table, columns in empty:
        for row in restored[table]:
            assert [row.pop(column) for column in columns] == [None] * len(columns)
    assert restored == content["data"]


def test_a_backup_does_not_stop_the_user(services, data) -> None:
    """It keeps the data of when it started, although something is saved meanwhile."""
    pieces = services.backups.create()
    beginning = next(pieces)
    services.tags.create("nueva")
    content = beginning + "".join(pieces)
    assert [tag["name"] for tag in _tables(content)["tags"]] == ["feria"]
    assert services.backups.create_if_changed(content) is not None
    assert services.backups.create_if_changed("".join(services.backups.create())) is None


def test_restored_ids_can_be_matched(session_factory, services, data) -> None:
    backup = "".join(services.backups.create())
    account = next(a for a in _tables(backup)["accounts"] if a["name"] == "Pesos")
    reordered = json.loads(backup)
    reordered["data"]["accounts"].remove(account)
    reordered["data"]["accounts"].insert(0, account)
    result = services.backups.restore(json.dumps(reordered), lambda _text: None)
    new_id = result.account_ids[data["pesos"]]
    assert new_id != data["pesos"]
    assert services.accounts.get(new_id).name == "Pesos"
    with session_factory() as session:
        entity_id = session.scalar(
            text("SELECT entity_id FROM audit_events WHERE entity_uuid = CAST(:uuid AS uuid)"),
            {"uuid": account["uuid"]},
        )
    assert entity_id == new_id


def _drop_field(tables) -> None:
    del tables["accounts"][0]["name"]


def _unknown_reference(tables) -> None:
    tables["movements"][0]["account_uuid"] = "6f2c1f6e-0d5c-4c39-9a44-3a1f6a3e9f10"


def _float_amount(tables) -> None:
    tables["movements"][0]["amount"] = 1.5


def _too_many_decimals(tables) -> None:
    tables["accounts"][0]["initial_balance"] = "1.23456"


def _naive_moment(tables) -> None:
    tables["accounts"][0]["created_at"] = "2026-01-01T00:00:00"


def _null_name(tables) -> None:
    tables["categories"][0]["name"] = None


def _long_name(tables) -> None:
    tables["tags"][0]["name"] = "x" * 61


def _repeated_account(tables) -> None:
    tables["accounts"].append(tables["accounts"][0])


def _missing_table(tables) -> None:
    del tables["tags"]


def _incomplete_transfer(tables) -> None:
    tables["movements"] = [m for m in tables["movements"] if m["kind"] != "TRANSFER_IN"]


def _wrong_currency(tables) -> None:
    movement = next(m for m in tables["movements"] if m["kind"] == "INCOME")
    movement["currency"] = "USD"


def _wrong_currency_of_what_repeats(tables) -> None:
    tables["recurring_items"][0]["currency"] = "UF"


def _answer_of_nothing(tables) -> None:
    tables["recurring_dates"][0]["item_uuid"] = "6f2c1f6e-0d5c-4c39-9a44-3a1f6a3e9f10"


@pytest.mark.parametrize(
    "damage",
    [
        _drop_field,
        _unknown_reference,
        _float_amount,
        _too_many_decimals,
        _naive_moment,
        _null_name,
        _long_name,
        _repeated_account,
        _missing_table,
        _incomplete_transfer,
        _wrong_currency,
        _wrong_currency_of_what_repeats,
        _answer_of_nothing,
    ],
)
def test_damaged_backups_are_rejected_before_restoring(
    services, data, damage: Callable[[dict[str, list]], None]
) -> None:
    content = json.loads("".join(services.backups.create()))
    damage(content["data"])
    with pytest.raises(ImportValidationError):
        services.backups.inspect(json.dumps(content))


def test_a_failed_restore_changes_nothing(services, data) -> None:
    before = "".join(services.backups.create())
    content = json.loads(before)
    content["data"]["movements"][-1]["amount"] = "-1"  # Only the database rejects it.
    broken = json.dumps(content)
    services.backups.inspect(broken)
    with pytest.raises(ImportValidationError, match="No se cambió nada"):
        services.backups.restore(broken, lambda _text: None)
    assert _tables("".join(services.backups.create())) == _tables(before)


def test_csv_files_move_the_data_to_another_database(session_factory, services, data) -> None:
    services.accounts.reactivate(
        next(a.id for a in services.accounts.list_all() if not a.is_active)
    )
    exported = {kind: "".join(services.csv.export(kind)) for kind in CsvKind}
    _clear(session_factory)
    services.tags.create("feria")

    for kind in (CsvKind.ACCOUNTS, CsvKind.CATEGORIES):
        assert services.csv.import_text(kind, exported[kind]).issues == ()
        assert "".join(services.csv.export(kind)) == exported[kind]
    summary = services.csv.import_text(CsvKind.MOVEMENTS, exported[CsvKind.MOVEMENTS])
    # The fee, the income and both expenses; the transfers only travel in a backup.
    assert (summary.new, summary.skipped, summary.errors) == (4, 4, 0)
    transfers_out = [
        line for line in exported[CsvKind.MOVEMENTS].splitlines() if "Transferencia" not in line
    ]
    assert "".join(services.csv.export(CsvKind.MOVEMENTS)).splitlines() == transfers_out

    again = services.csv.import_text(CsvKind.MOVEMENTS, exported[CsvKind.MOVEMENTS])
    assert (again.new, again.skipped) == (0, 8)
    with session_factory() as session:
        actions = session.scalars(
            text("SELECT DISTINCT action FROM audit_events WHERE entity_type = 'Movement'")
        ).all()
    assert actions == ["IMPORT"]
