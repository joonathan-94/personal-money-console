from __future__ import annotations

import json
from dataclasses import replace
from datetime import date, timedelta
from decimal import Decimal

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from money_console.application import AccountInput, AppServices, MovementInput, TransferInput
from money_console.application.csv_service import CsvKind
from money_console.application.errors import ImportValidationError
from money_console.application.ports import ActivityFilter
from money_console.domain.credit_card import CardTerms
from money_console.domain.enums import AccountType, CurrencyUnit, KakeiboGroup, MovementKind
from money_console.domain.money import Money
from money_console.domain.period import business_today
from money_console.infrastructure.unit_of_work import SqlAlchemyUnitOfWork

pytestmark = pytest.mark.integration

TODAY = business_today()
CLP = CurrencyUnit.CLP
# It closed yesterday, or on the last day of the month before.
TERMS = CardTerms(
    (TODAY - timedelta(days=1)).day, 28, Money(Decimal(500_000), CLP), Decimal("5.25")
)


@pytest.fixture
def services(session_factory) -> AppServices:
    return AppServices.build(lambda: SqlAlchemyUnitOfWork(session_factory), None)


@pytest.fixture
def card(services) -> int:
    services.categories.create("Compras", KakeiboGroup.OPTIONAL)
    data = AccountInput("Visa", AccountType.CREDIT, CLP, Decimal(0), date(2020, 1, 1), card=TERMS)
    return services.accounts.create(data).id


def _buy(services, card: int, days_ago: int, amount: int, installments: int | None = None) -> int:
    category = services.categories.list_all()[0].id
    day = TODAY - timedelta(days=days_ago)
    return services.movements.create(
        MovementInput(
            card,
            MovementKind.EXPENSE,
            Decimal(amount),
            day,
            category_id=category,
            installments=installments,
        )
    ).id


def test_the_terms_are_kept_and_can_be_removed(services, card) -> None:
    assert services.accounts.get(card).card == TERMS
    plain = AccountInput("Visa", AccountType.CREDIT, CLP, Decimal(0), date(2020, 1, 1))
    services.accounts.update(card, plain)
    assert services.accounts.get(card).card is None


def test_the_history_tells_what_changed_in_a_card(services, card) -> None:
    changed = CardTerms(TERMS.closing_day, 15, Money(Decimal(600_000), CLP), Decimal("7.5"))
    data = AccountInput("Visa", AccountType.CREDIT, CLP, Decimal(0), date(2020, 1, 1))
    services.accounts.update(card, replace(data, card=TERMS))
    services.accounts.update(card, replace(data, card=changed))
    page = services.activity.list_page(ActivityFilter(("Account",), entity_id=card))
    updated, created = page.records
    assert {c.field: (c.before, c.after) for c in updated.changes} == {
        "due_day": ("28", "15"),
        "credit_limit": ("$500.000", "$600.000"),
        "minimum_percent": ("5,25", "7,5"),
    }
    # Saving the same values is not an event.
    assert {c.field: c.after for c in created.changes}["due_day"] == "28"


def test_the_statement_reads_only_what_it_needs(services, session_factory, card) -> None:
    bank = services.accounts.create(
        AccountInput("Banco", AccountType.CHECKING, CLP, Decimal(900_000), date(2020, 1, 1))
    ).id
    old = _buy(services, card, 400, 12_000)
    in_parts = _buy(services, card, 95, 120_000, 12)
    finished = _buy(services, card, 1600, 30_000, 3)
    deleted = _buy(services, card, 0, 7_000)
    services.movements.delete(deleted)
    _buy(services, card, 0, 9_000)
    services.transfers.create(TransferInput(bank, card, Decimal(42_000), TODAY, "Pago"))

    since = TODAY - timedelta(days=60)
    with SqlAlchemyUnitOfWork(session_factory) as uow:
        found = uow.movements.list_for_cards({card: since})
        assert uow.movements.list_for_cards({}) == []
    assert [(m.amount, m.installments) for m in found] == [
        (Decimal(120_000), 12),
        (Decimal(9_000), None),
        (Decimal(42_000), None),
    ]
    assert len({old, in_parts, finished}) == 3

    status = services.accounts.list_all()[1].card_status
    assert status.debt == Money(Decimal(129_000), CLP)
    assert status.to_pay + status.next_amount + status.later == status.debt
    assert status.available == Money(Decimal(371_000), CLP)


@pytest.mark.parametrize(
    "change",
    [
        "closing_day = NULL",
        "closing_day = 32",
        "due_day = 0",
        "credit_limit = 0",
        "credit_limit = 10.5",
        "minimum_percent = 101",
        "account_type = 'CASH', nature = 'ASSET'",
    ],
)
def test_the_database_rejects_impossible_terms(integration_engine, card, change) -> None:
    with pytest.raises(IntegrityError), integration_engine.begin() as connection:
        connection.execute(text(f"UPDATE accounts SET {change} WHERE id = {card}"))  # noqa: S608


def test_the_database_rejects_impossible_installments(integration_engine, services, card) -> None:
    movement_id = _buy(services, card, 1, 10_000, 2)
    for change in ("installments = 1", "installments = 49"):
        with pytest.raises(IntegrityError), integration_engine.begin() as connection:
            connection.execute(text(f"UPDATE movements SET {change} WHERE id = {movement_id}"))  # noqa: S608


def test_a_backup_keeps_the_cards(services, card) -> None:
    _buy(services, card, 1, 10_000, 2)
    before = (services.accounts.list_all(), services.movements.search())
    backup = "".join(services.backups.create())
    services.backups.restore(backup, lambda _pieces: None)
    after = (services.accounts.list_all(), services.movements.search())
    assert [a.card for a in after[0]] == [TERMS]
    assert after[0][0].card_status == before[0][0].card_status
    assert [m.installments for m in after[1].items] == [2]

    for wrong in ("2", True, 2.0, 1):
        content = json.loads(backup)
        content["data"]["movements"][0]["installments"] = wrong
        with pytest.raises(ImportValidationError):
            services.backups.restore(json.dumps(content), lambda _pieces: None)


def test_installments_travel_in_the_csv(services, card) -> None:
    _buy(services, card, 1, 10_000, 2)
    _buy(services, card, 2, 10_000)
    exported = "".join(services.csv.export(CsvKind.MOVEMENTS))
    for movement in services.movements.search().items:
        services.movements.delete(movement.id)
    header = "fecha;tipo;cuenta;monto;categoria;descripcion;cuotas\n"
    day = f"{TODAY:%Y-%m-%d}"
    summary = services.csv.import_text(
        CsvKind.MOVEMENTS,
        f"{header}{day};Gasto;Visa;900;Compras;;3\n{day};Gasto;Visa;901;Compras;;1\n"
        f"{day};Gasto;Visa;902;Compras;;\n",
    )
    assert summary.new == 3
    assert ";cuotas;" in exported.splitlines()[0]
    found = {m.amount.amount: m.installments for m in services.movements.search().items}
    assert found == {Decimal(900): 3, Decimal(901): None, Decimal(902): None}
    for wrong in ("2,5", "60", "dos"):
        with pytest.raises(ImportValidationError):
            services.csv.import_text(
                CsvKind.MOVEMENTS, f"{header}{day};Gasto;Visa;950;Compras;;{wrong}\n"
            )
