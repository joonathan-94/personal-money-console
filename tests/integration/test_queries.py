"""The number of queries must not depend on how much data there is."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import pytest
from sqlalchemy import Engine, event, text

from money_console.application import AccountInput, AppServices, MovementInput
from money_console.application.csv_service import CsvKind
from money_console.application.errors import ConflictError
from money_console.application.ports import ReportFilter
from money_console.domain.enums import (
    AccountType,
    AuditAction,
    CurrencyUnit,
    KakeiboGroup,
    MovementDirection,
    MovementKind,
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
    ("name", "limit"), [("home", 9), ("movements", 6), ("review", 7), ("report", 5)]
)
def test_opening_a_section_takes_a_fixed_number_of_queries(
    integration_engine, services, add_days, name, limit
) -> None:
    open_section = {
        "home": lambda: services.dashboard.get(USD),
        "movements": services.movements.search,
        "review": lambda: services.reviews.get_period(CURRENT, USD),
        "report": lambda: services.reports.generate(
            ReportFilter(CURRENT.shift(-1).start, CURRENT.end), USD
        ),
    }[name]
    add_days(range(2))
    with _watch(integration_engine) as few:
        open_section()
    add_days(range(2, 20))
    with _watch(integration_engine) as many:
        open_section()
    assert len(many) == len(few) <= limit


def test_exporting_does_not_send_a_value_per_movement(
    integration_engine, services, add_days
) -> None:
    """PostgreSQL accepts 65535 values per query: with more movements, exporting failed."""
    add_days(range(1))
    with _watch(integration_engine) as few:
        services.csv.export(CsvKind.MOVEMENTS)
    add_days(range(1, 5))
    with _watch(integration_engine) as many:
        exported = services.csv.export(CsvKind.MOVEMENTS)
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
    assert len(sent) <= 7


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
                    "SELECT a.entity_id - :first, a.action, a.summary FROM audit_events a "
                    "JOIN movements m ON m.uuid = a.entity_uuid AND m.id = a.entity_id "
                    "WHERE a.entity_type = 'Movement' AND m.id >= :first ORDER BY a.id",
                )
            ]

    with SqlAlchemyUnitOfWork(session_factory) as uow:
        for movement, tag_ids in entries():
            saved = uow.movements.save(movement, audit_action=AuditAction.IMPORT)
            uow.movements.set_tags(saved.id, tag_ids)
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
