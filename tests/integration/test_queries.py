"""The number of queries must not depend on how much data there is."""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from itertools import count

import pytest
from sqlalchemy import Engine, event, text

from money_console.application import (
    AccountInput,
    AppServices,
    MovementInput,
    PlanInput,
    RecurringInput,
)
from money_console.application.csv_service import CsvKind
from money_console.application.errors import ConflictError, OperationStoppedError
from money_console.application.ports import (
    ActivityFilter,
    MovementFilter,
    MovementTotal,
    ReportFilter,
)
from money_console.domain.credit_card import CardTerms
from money_console.domain.enums import (
    AccountType,
    AuditAction,
    CurrencyUnit,
    Frequency,
    KakeiboGroup,
    MovementDirection,
    MovementKind,
    RecurringKind,
)
from money_console.domain.exchange_rate import ExchangeRate
from money_console.domain.money import Money
from money_console.domain.movement import Movement
from money_console.domain.period import Period
from money_console.infrastructure.unit_of_work import SqlAlchemyUnitOfWork

pytestmark = pytest.mark.integration

CURRENT = Period.current()
USD = CurrencyUnit.USD


@pytest.fixture
def services(session_factory) -> AppServices:
    return AppServices.build(lambda: SqlAlchemyUnitOfWork(session_factory), None)


@pytest.fixture
def account_id(services) -> int:
    return services.accounts.create(
        AccountInput("Caja", AccountType.CASH, CurrencyUnit.CLP, Decimal(0), date(2026, 1, 1))
    ).id


@pytest.fixture
def category_id(services) -> int:
    return services.categories.create("Comida", KakeiboGroup.SURVIVAL).id


@pytest.fixture
def add_days(services, account_id, category_id) -> Callable[[range], None]:
    """Add an expense and a dollar rate on each of the given days of the last two months."""
    tag_id = services.tags.create("feria").id
    start = CURRENT.shift(-1).start

    def add(days: range) -> None:
        for number in days:
            day = start + timedelta(days=number)
            services.rates.register_manual(USD, Decimal(900 + number), day)
            services.movements.create(
                MovementInput(
                    account_id,
                    MovementKind.EXPENSE,
                    Decimal(1000),
                    day,
                    category_id=category_id,
                    tag_ids=frozenset([tag_id]),
                )
            )
            item_id = services.recurring.create(
                RecurringInput(
                    f"Pago {number}",
                    RecurringKind.INCOME,
                    Decimal(1000),
                    account_id,
                    Frequency.WEEKLY,
                    day,
                )
            )
            services.recurring.skip(item_id, day)

    return add


@pytest.fixture
def add_cards(services, category_id) -> Callable[[int], None]:
    """Add credit cards with a closing day and a purchase in installments."""

    def add(count: int) -> None:
        for day in range(1, count + 1):
            card = AccountInput(
                f"Tarjeta {count}-{day}",
                AccountType.CREDIT,
                CurrencyUnit.CLP,
                Decimal(0),
                date(2026, 1, 1),
                card=CardTerms(day, 20),
            )
            services.movements.create(
                MovementInput(
                    services.accounts.create(card).id,
                    MovementKind.EXPENSE,
                    Decimal(1000),
                    CURRENT.shift(-1).start,
                    category_id=category_id,
                    installments=3,
                )
            )

    return add


@contextmanager
def _watch(engine: Engine) -> Iterator[list[int]]:
    """Collect how many values each query sends."""
    sent: list[int] = []

    def record(_conn, _cursor, _statement, parameters, *_: object) -> None:
        sent.append(len(parameters or ()))

    event.listen(engine, "before_cursor_execute", record)
    try:
        yield sent
    finally:
        event.remove(engine, "before_cursor_execute", record)


@pytest.mark.parametrize(
    ("name", "limit"),
    [
        ("home", 14),
        ("accounts", 3),
        ("movements", 6),
        ("recurring", 6),
        ("plan", 8),
        ("review", 8),
        ("report", 5),
        ("history", 1),
        ("habits", 1),
        ("asking", 12),
    ],
)
def test_opening_a_section_takes_a_fixed_number_of_queries(
    integration_engine, services, account_id, category_id, add_days, add_cards, name, limit
) -> None:
    services.plans.save(CURRENT, PlanInput(Decimal(1000), Decimal(100)))
    add_cards(1)
    amounts = count(5)  # The same one twice would be asked about.
    open_section = {
        "accounts": services.accounts.list_all,
        "home": lambda: services.dashboard.get(USD),
        "movements": services.movements.search,
        "history": lambda: services.activity.list_page(ActivityFilter()),
        "recurring": services.recurring.get_page,
        "plan": lambda: services.plans.get_period(CURRENT, USD),
        "review": lambda: services.reviews.get_period(CURRENT, USD),
        "report": lambda: services.reports.generate(
            ReportFilter(CURRENT.shift(-1).start, CURRENT.end), USD
        ),
        "habits": lambda: services.movements.get_habits(
            MovementKind.EXPENSE, accounts=[account_id], categories=[category_id]
        ),
        "asking": lambda: services.movements.create(
            MovementInput(account_id, MovementKind.INCOME, Decimal(next(amounts)), CURRENT.start),
            ask=True,
        ),
    }[name]
    add_days(range(2))
    with _watch(integration_engine) as few:
        open_section()
    add_days(range(2, 20))
    add_cards(5)
    with _watch(integration_engine) as many:
        open_section()
    assert len(many) == len(few) <= limit


def test_exporting_does_not_send_a_value_per_movement(
    integration_engine, services, add_days
) -> None:
    """PostgreSQL accepts 65535 values per query: with more movements, exporting failed."""
    add_days(range(1))
    with _watch(integration_engine) as few:
        "".join(services.csv.export(CsvKind.MOVEMENTS))
    add_days(range(1, 5))
    with _watch(integration_engine) as many:
        exported = "".join(services.csv.export(CsvKind.MOVEMENTS))
    assert many == few
    assert exported.count("feria") == 5


def test_importing_saves_the_movements_in_batches(
    integration_engine, services, account_id, category_id
) -> None:
    rows = "".join(
        f"2026-01-{number + 1:02};{kind}\n"
        for number, kind in enumerate(["Gasto;Caja;100;Comida;", "Ingreso;Caja;300;;"] * 10)
    )
    with _watch(integration_engine) as sent:
        summary = services.csv.import_text(
            CsvKind.MOVEMENTS, f"fecha;tipo;cuenta;monto;categoria;descripcion\n{rows}"
        )
    assert summary.new == 20
    assert len(sent) <= 8


def test_many_rates_are_the_ones_found_one_by_one(session_factory) -> None:
    def rate(value: int, day: int, hour: int, currency: CurrencyUnit = USD) -> ExchangeRate:
        return ExchangeRate(
            rate_type=currency,
            value_clp=Decimal(value),
            effective_date=date(2026, 1, day),
            fetched_at=datetime(2026, 1, 20, hour, tzinfo=UTC),
            source="manual",
            is_manual=True,
        )

    days = [date(2026, 1, day) for day in range(1, 13)]
    with SqlAlchemyUnitOfWork(session_factory) as uow:
        saved = [
            uow.rates.save(item)
            for item in (
                rate(900, 3, 10),
                rate(910, 5, 12),  # Fetched later than the next one, so it wins.
                rate(911, 5, 9),
                rate(920, 8, 10),
                rate(921, 8, 10),  # A tie in everything: the last one saved wins.
                rate(39_000, 4, 10, CurrencyUnit.UF),
            )
        ]
        expected = {day: uow.rates.get_effective_rate(USD, day) for day in days}
        found = uow.rates.get_effective_rates(USD, days)
        assert found == {day: item for day, item in expected.items() if item is not None}
        assert [found[date(2026, 1, day)].value_clp for day in (3, 5, 8, 12)] == [
            900,
            910,
            921,
            921,
        ]
        assert uow.rates.get_many([saved[0].id, saved[5].id]) == {
            item.id: item for item in (saved[0], saved[5])
        }


def _expense(account_id: int, category_id: int | None, day: int) -> Movement:
    kind = MovementKind.EXPENSE if category_id else MovementKind.INCOME
    return Movement(
        account_id=account_id,
        kind=kind,
        direction=MovementDirection.OUTFLOW if category_id else MovementDirection.INFLOW,
        amount=Money(Decimal(100 + day), CurrencyUnit.CLP),
        occurred_on=date(2026, 1, day),
        category_id=category_id,
        description=None if day % 2 else "con texto",
    )


def test_a_batch_leaves_the_same_as_saving_one_by_one(
    session_factory, services, account_id, category_id
) -> None:
    tags = [services.tags.create(name).id for name in ("a", "b")]

    def entries() -> list[tuple[Movement, list[int]]]:
        return [
            (_expense(account_id, category_id if day % 3 else None, day), tags[: day % 3])
            for day in range(1, 8)
        ]

    def read(first_id: int) -> list[list[tuple]]:
        with session_factory() as session:
            return [
                [tuple(row) for row in session.execute(text(query), {"first": first_id})]
                for query in (
                    "SELECT id - :first, account_id, kind, direction, amount, currency, "
                    "occurred_on, description, category_id, deleted_at FROM movements "
                    "WHERE id >= :first ORDER BY id",
                    "SELECT movement_id - :first, tag_id FROM movement_tags "
                    "WHERE movement_id >= :first ORDER BY 1, 2",
                    "SELECT a.entity_id - :first, a.action, a.summary, a.changes "
                    "FROM audit_events a "
                    "JOIN movements m ON m.uuid = a.entity_uuid AND m.id = a.entity_id "
                    "WHERE a.entity_type = 'Movement' AND m.id >= :first ORDER BY a.id",
                )
            ]

    with SqlAlchemyUnitOfWork(session_factory) as uow:
        for movement, tag_ids in entries():
            uow.movements.save(movement, tag_ids=tag_ids, audit_action=AuditAction.IMPORT)
        uow.commit()
    one_by_one = read(1)
    with SqlAlchemyUnitOfWork(session_factory) as uow:
        uow.movements.add_many(entries(), audit_action=AuditAction.IMPORT)
        uow.commit()
    assert read(8) == one_by_one
    assert [len(rows) for rows in one_by_one] == [7, 7, 7]


def test_a_failed_batch_saves_nothing(session_factory, services, account_id, category_id) -> None:
    repeated = _expense(account_id, category_id, 1)
    with (
        pytest.raises(ConflictError),
        SqlAlchemyUnitOfWork(session_factory) as uow,
    ):
        uow.movements.add_many(
            [(_expense(account_id, category_id, 2), []), (repeated, []), (repeated, [])],
            audit_action=AuditAction.IMPORT,
        )
    assert services.movements.search().total == 0


def test_the_last_pages_are_the_same_read_from_the_end(session_factory, services, add_days) -> None:
    add_days(range(4))
    add_days(range(3))  # Several on the same day: the order must not depend on the direction.
    expected = [item.id for item in services.movements.search().items]
    assert len(expected) == 7
    criteria = MovementFilter()
    with SqlAlchemyUnitOfWork(session_factory) as uow:
        for limit in (1, 3, 100):
            for offset in range(10):
                rows = uow.movements.search(criteria, limit=limit, offset=offset, total=7)
                assert [row.id for row in rows] == expected[offset : offset + limit]
    page = services.movements.search(limit=3, offset=5)
    assert ([item.id for item in page.items], page.total) == (expected[5:], 7)


def test_a_report_by_month_adds_the_same_as_by_day(session_factory, services, add_days) -> None:
    add_days(range(35))
    dollars = services.accounts.create(
        AccountInput("USD", AccountType.CASH, USD, Decimal(0), date(2026, 1, 1))
    ).id
    for day in (CURRENT.start, CURRENT.end):
        services.movements.create(MovementInput(dollars, MovementKind.INCOME, Decimal("1.25"), day))
    dates = (CURRENT.shift(-1).start, CURRENT.end)

    def add_up(totals: Sequence[MovementTotal]) -> Counter:
        added = Counter()
        for total in totals:
            month = total.occurred_on.replace(day=1)
            added[total.kind, total.category_id, month, total.amount.unit] += total.amount.amount
        return added

    with SqlAlchemyUnitOfWork(session_factory) as uow:
        by_day = uow.movements.period_totals(*dates)
        by_month = uow.movements.period_totals(*dates, by_month=CurrencyUnit.CLP)
    assert add_up(by_day) == add_up(by_month)
    # Dollars keep their dates, which decide the rate.
    assert (len(by_day), len(by_month)) == (37, 4)


def test_what_takes_too_long_is_stopped(session_factory) -> None:
    with pytest.raises(OperationStoppedError, match="tardó demasiado"):  # noqa: SIM117
        with SqlAlchemyUnitOfWork(session_factory) as uow:
            assert uow._session.scalar(text("SHOW statement_timeout")) == "1min"
            assert uow._session.scalar(text("SHOW lock_timeout")) == "10s"
            uow._session.execute(text("SET LOCAL statement_timeout = 20"))
            uow._session.execute(text("SELECT pg_sleep(5)"))


def test_a_restore_does_not_wait_forever_for_others(integration_engine, services) -> None:
    backup = "".join(services.backups.create())

    @event.listens_for(integration_engine, "before_cursor_execute", retval=True)
    def hurry(_conn, _cursor, statement, parameters, *_: object):
        if statement.startswith("LOCK TABLE"):
            statement = f"SET LOCAL lock_timeout = 50; {statement}"
        return statement, parameters

    try:
        with integration_engine.connect() as other:
            other.execute(text("LOCK TABLE movements IN SHARE MODE"))
            with pytest.raises(OperationStoppedError, match="Otra operación"):
                services.backups.restore(backup, lambda _pieces: None)
    finally:
        event.remove(integration_engine, "before_cursor_execute", hurry)
