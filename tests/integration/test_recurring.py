from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from money_console.application import (
    AccountInput,
    AppServices,
    ConfirmInput,
    RecurringInput,
    TransferInput,
)
from money_console.application.errors import ConflictError
from money_console.bootstrap import resolve_alembic_script_location
from money_console.domain.enums import (
    AccountType,
    CurrencyUnit,
    Frequency,
    KakeiboGroup,
    RecurringKind,
    ResolutionStatus,
)
from money_console.domain.period import business_today
from money_console.domain.recurring import ResolvedDate
from money_console.infrastructure.database import apply_migrations
from money_console.infrastructure.unit_of_work import SqlAlchemyUnitOfWork

pytestmark = pytest.mark.integration

TODAY = business_today()


@pytest.fixture
def services(session_factory) -> AppServices:
    return AppServices.build(lambda: SqlAlchemyUnitOfWork(session_factory), None)


@pytest.fixture
def accounts(services) -> tuple[int, int]:
    return tuple(
        services.accounts.create(
            AccountInput(name, AccountType.SAVINGS, CurrencyUnit.CLP, Decimal(0), TODAY)
        ).id
        for name in ("Banco", "Ahorro")
    )


@pytest.fixture
def rent(services, accounts) -> int:
    home = services.categories.create("Vivienda", KakeiboGroup.SURVIVAL).id
    return services.recurring.create(
        RecurringInput(
            "Arriendo",
            RecurringKind.EXPENSE,
            Decimal(385_000),
            accounts[0],
            Frequency.MONTHLY,
            TODAY,
            TODAY + timedelta(days=900),
            category_id=home,
        )
    )


def _audit(session, entity: str) -> list[str]:
    query = "SELECT action FROM audit_events WHERE entity_type = :entity ORDER BY id"
    return list(session.scalars(text(query), {"entity": entity}))


def test_life_cycle(services, accounts, rent, db_session) -> None:
    recurring = services.recurring
    saving = recurring.create(
        RecurringInput(
            "Ahorro",
            RecurringKind.TRANSFER,
            Decimal(90_000),
            accounts[0],
            Frequency.WEEKLY,
            TODAY,
            to_account_id=accounts[1],
        )
    )
    (item, _saving) = sorted(recurring.get_page().items, key=lambda i: i.id)
    assert (item.name, item.category_name, item.next_on) == ("Arriendo", "Vivienda", TODAY)
    assert item.ends_on == TODAY + timedelta(days=900)

    recurring.confirm(rent, TODAY, ConfirmInput(Decimal(391_500), TODAY))
    recurring.confirm(saving, TODAY, ConfirmInput(Decimal(90_000), TODAY))
    recurring.skip(saving, TODAY + timedelta(days=7))
    balances = [account.balance.amount for account in services.accounts.list_all()]
    assert balances == [90_000, -481_500]

    skipped, transferred = recurring.list_records(saving)
    assert (skipped.status, skipped.amount) == (ResolutionStatus.SKIPPED, None)
    assert (transferred.amount.amount, transferred.can_reopen) == (90_000, False)
    transfer = next(m for m in services.movements.search().items if m.transfer_id)
    services.transfers.delete(transfer.transfer_id)
    assert recurring.list_records(saving)[1].can_reopen
    recurring.reopen(saving, TODAY)
    assert TODAY in {d.due_on for d in recurring.get_page().upcoming if d.item_id == saving}

    recurring.pause(saving)
    assert {d.item_id for d in recurring.get_page().upcoming} <= {rent}
    recurring.resume(saving)
    recurring.delete(saving)
    assert [item.id for item in recurring.get_page().items] == [rent]
    actions = ["CREATE", "CREATE", "DEACTIVATE", "RESTORE", "DELETE"]
    assert _audit(db_session, "RecurringItem") == actions
    assert _audit(db_session, "RecurringDate") == ["CREATE", "CREATE", "CREATE", "DELETE"]
    left = "SELECT count(*) FROM recurring_dates"
    assert db_session.scalar(text(left)) == 1


def test_the_database_rejects_a_second_answer(session_factory, services, rent, monkeypatch) -> None:
    """Two windows may confirm the same date at the same time."""
    services.recurring.confirm(rent, TODAY, ConfirmInput(Decimal(1), TODAY))
    monkeypatch.setattr(
        "money_console.application.recurring_service.read_answers", lambda *_args: {}
    )
    with pytest.raises(ConflictError):
        services.recurring.confirm(rent, TODAY, ConfirmInput(Decimal(1), TODAY))
    assert services.movements.search().total == 1, "The second movement must not stay either."


@pytest.mark.parametrize(
    "statement",
    [
        "UPDATE recurring_items SET kind = 'INCOME'",
        "UPDATE recurring_items SET kind = 'TRANSFER'",
        "UPDATE recurring_items SET amount = 0",
        "UPDATE recurring_items SET amount = 1.5",
        "UPDATE recurring_items SET ends_on = starts_on - 1",
        "UPDATE recurring_items SET frequency = 'DAILY'",
        "UPDATE recurring_items SET name = ' '",
        "UPDATE recurring_dates SET status = 'CONFIRMED'",
    ],
)
def test_the_database_rejects_what_breaks_the_rules(db_session, services, rent, statement) -> None:
    services.recurring.skip(rent, TODAY)
    with pytest.raises(IntegrityError):
        db_session.execute(text(statement))


def test_answers_of_past_years_are_not_read(session_factory, services, rent) -> None:
    old = date(TODAY.year - 3, 1, 1)
    with SqlAlchemyUnitOfWork(session_factory) as uow:
        for day in (old, TODAY):
            uow.recurring.resolve(ResolvedDate(rent, day, ResolutionStatus.SKIPPED))
        assert uow.recurring.resolved_dates([rent], old) == {rent: {old, TODAY}}
        assert uow.recurring.resolved_dates([rent], TODAY) == {rent: {TODAY}}
        assert uow.recurring.resolved_dates([], old) == {}


def test_updating_from_version_0_5_keeps_the_data(integration_engine, services, accounts) -> None:
    services.transfers.create(TransferInput(*accounts, Decimal(500), TODAY))
    before = services.dashboard.get().overview
    with integration_engine.begin() as connection:
        connection.execute(text("DROP TABLE recurring_dates, recurring_items, monthly_plans"))
        connection.execute(text("ALTER TABLE audit_events DROP COLUMN changes"))
        connection.execute(text("ALTER TABLE movements DROP COLUMN installments"))
        connection.execute(
            text(
                "ALTER TABLE accounts DROP COLUMN closing_day, DROP COLUMN due_day, "
                "DROP COLUMN credit_limit, DROP COLUMN minimum_percent"
            )
        )
        connection.execute(
            text("UPDATE alembic_version SET version_num = '0002_closed_budget_amount'")
        )

    url = integration_engine.url.render_as_string(hide_password=False)
    apply_migrations(url, script_location=resolve_alembic_script_location())
    after = services.dashboard.get()
    assert after.overview == before
    assert (after.upcoming, after.plan, after.lacks_plan) == ((), None, False)
