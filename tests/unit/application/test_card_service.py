from __future__ import annotations

from dataclasses import replace
from datetime import date
from decimal import Decimal

import pytest

from money_console.application import (
    AccountInput,
    MovementInput,
    PlanInput,
    RecurringInput,
    TransferInput,
    account_service,
    card_service,
    checks,
    dashboard_service,
    recurring_service,
)
from money_console.application.errors import NotFoundError, ValidationError
from money_console.domain.account import AccountValidationError
from money_console.domain.credit_card import CardTerms, CardValidationError
from money_console.domain.enums import (
    AccountType,
    CurrencyUnit,
    Frequency,
    KakeiboGroup,
    MovementDirection,
    MovementKind,
    RecurringKind,
)
from money_console.domain.money import Money
from money_console.domain.movement import MovementValidationError
from money_console.domain.period import Period

TODAY = date(2026, 12, 28)
CLP, USD = CurrencyUnit.CLP, CurrencyUnit.USD
TERMS = CardTerms(25, 10, Money(Decimal(500_000), CLP), Decimal(5))


@pytest.fixture(autouse=True)
def set_today(monkeypatch):
    def change(day: date) -> None:
        modules = (account_service, card_service, checks, dashboard_service, recurring_service)
        for module in modules:
            monkeypatch.setattr(module, "business_today", lambda: day)

    change(TODAY)
    return change


@pytest.fixture
def bank(services) -> int:
    return services.accounts.create(
        AccountInput("Banco", AccountType.CHECKING, CLP, Decimal(900_000), date(2026, 1, 1))
    ).id


@pytest.fixture
def card_input() -> AccountInput:
    opened = date(2026, 1, 1)
    return AccountInput("Visa", AccountType.CREDIT, CLP, Decimal(0), opened, card=TERMS)


@pytest.fixture
def card(services, card_input) -> int:
    return services.accounts.create(card_input).id


@pytest.fixture
def category(services) -> int:
    return services.categories.create("Compras", KakeiboGroup.OPTIONAL).id


@pytest.fixture
def buy(services, card, category):
    def add(day: date, amount: int, installments: int | None = None, text: str = "Compra") -> int:
        return services.movements.create(
            MovementInput(
                card,
                MovementKind.EXPENSE,
                Decimal(amount),
                day,
                text,
                category_id=category,
                installments=installments,
            )
        ).id

    return add


@pytest.fixture
def pay(services, bank, card):
    def add(day: date, amount: int) -> None:
        services.transfers.create(TransferInput(bank, card, Decimal(amount), day, "Pago"))

    return add


def _clp(amount: int) -> Money:
    return Money(Decimal(amount), CLP)


def _status(services, card: int):
    return next(a for a in services.accounts.list_all() if a.id == card).card_status


def test_the_accounts_tell_what_the_card_asks_for(services, card, buy, pay) -> None:
    buy(date(2026, 12, 20), 90_000, 3)
    buy(date(2026, 12, 21), 70_000)
    buy(date(2026, 12, 27), 15_000)
    pay(date(2026, 12, 28), 30_000)
    status = _status(services, card)
    assert (status.billed, status.to_pay) == (_clp(100_000), _clp(70_000))
    assert (status.next_amount, status.later) == (_clp(45_000), _clp(30_000))
    assert (status.available, status.minimum) == (_clp(355_000), _clp(0))


def test_a_card_without_terms_works_as_before(services, card_input) -> None:
    plain = services.accounts.create(replace(card_input, card=None))
    account = services.accounts.list_all()[0]
    assert (account.card, account.card_status) == (None, None)
    assert services.dashboard.get().upcoming == ()
    with pytest.raises(NotFoundError, match="día de corte"):
        services.cards.get_statement(plain.id)


def test_the_debt_of_the_beginning_is_owed_since_its_day(services, card_input) -> None:
    # Before the closing it is part of the statement; after it, it waits for the next one.
    for day, expected in ((date(2026, 12, 25), 40_000), (date(2026, 12, 26), 0)):
        data = replace(card_input, initial_balance=Decimal(-40_000), initial_balance_date=day)
        assert _status(services, services.accounts.create(data).id).to_pay == _clp(expected)


def test_invalid_terms(services, card_input, bank) -> None:
    with pytest.raises(AccountValidationError, match="Solo una tarjeta"):
        services.accounts.create(replace(card_input, account_type=AccountType.CHECKING))
    with pytest.raises(AccountValidationError):
        services.accounts.create(replace(card_input, currency=USD))
    with pytest.raises(CardValidationError):
        CardTerms(25, 10, minimum_percent=Decimal("5.123"))


def test_installments_are_only_for_card_purchases(services, bank, card, buy, category) -> None:
    day = TODAY
    expense = MovementInput(
        bank, MovementKind.EXPENSE, Decimal(60_000), day, category_id=category, installments=3
    )
    with pytest.raises(ValidationError, match="tarjeta de crédito"):
        services.movements.create(expense)
    for wrong in (
        MovementInput(
            card,
            MovementKind.ADJUSTMENT,
            Decimal(100),
            day,
            direction=MovementDirection.OUTFLOW,
            installments=3,
        ),
        replace(expense, account_id=card, installments=1),
        replace(expense, account_id=card, installments=49),
    ):
        with pytest.raises(MovementValidationError, match="cuotas"):
            services.movements.create(wrong)
    movement_id = buy(day, 60_000, 6)
    assert services.movements.get(movement_id).installments == 6
    data = replace(expense, account_id=card, installments=None)
    assert services.movements.update(movement_id, data).installments is None


def test_the_payment_waits_among_the_others(
    services, bank, card, category, buy, pay, set_today
) -> None:
    buy(date(2026, 12, 20), 40_000)
    for name, day in (("Antes", date(2027, 1, 3)), ("Después", date(2027, 1, 15))):
        services.recurring.create(
            RecurringInput(
                name,
                RecurringKind.EXPENSE,
                Decimal(1),
                bank,
                Frequency.MONTHLY,
                day,
                category_id=category,
            )
        )
    upcoming = services.dashboard.get().upcoming
    assert [entry.name for entry in upcoming] == ["Antes", "Pagar Visa", "Después"]
    payment = upcoming[1]
    assert (payment.card_id, payment.item_id, payment.amount) == (card, None, _clp(40_000))
    assert (payment.due_on, payment.days_left) == (date(2027, 1, 10), 13)
    assert services.recurring.get_page().upcoming == upcoming

    set_today(date(2027, 1, 12))
    late = next(e for e in services.dashboard.get().upcoming if e.card_id == card)
    assert late.is_late
    pay(date(2027, 1, 12), 40_000)
    assert all(entry.card_id is None for entry in services.dashboard.get().upcoming)


def test_a_card_already_paid_with_a_recurring_transfer_is_not_repeated(
    services, bank, card, buy
) -> None:
    buy(date(2026, 12, 20), 40_000)
    transfer = RecurringInput(
        "Pago de la tarjeta",
        RecurringKind.TRANSFER,
        Decimal(40_000),
        bank,
        Frequency.MONTHLY,
        date(2027, 1, 10),
        to_account_id=card,
    )
    item = services.recurring.create(transfer)
    assert [e.name for e in services.dashboard.get().upcoming] == ["Pago de la tarjeta"]
    # That one would arrive late, so the card still has to be paid.
    services.recurring.update(item, replace(transfer, next_on=date(2027, 1, 11)))
    names = [e.name for e in services.dashboard.get().upcoming]
    assert names == ["Pagar Visa", "Pago de la tarjeta"]


def test_paying_the_card_is_not_a_fixed_expense_of_the_plan(services, card, buy) -> None:
    """The purchases already counted on their dates."""
    services.plans.save(Period(2026, 12), PlanInput(Decimal(500_000), Decimal(0)))
    before = services.dashboard.get().plan
    buy(date(2026, 11, 20), 40_000)
    view = services.dashboard.get()
    assert [entry.card_id for entry in view.upcoming] == [card]
    assert view.plan == before


def test_a_statement_adds_up(services, card, buy, pay) -> None:
    buy(date(2026, 11, 20), 50_000, text="Botas")
    buy(date(2026, 12, 1), 90_000, 3, text="Lentes")
    pay(date(2026, 12, 9), 50_000)
    statement = services.cards.get_statement(card)
    assert statement.statement.closing == date(2026, 12, 25)
    assert statement.is_closed
    assert statement.previous_balance == _clp(50_000)
    assert [(line.description, line.amount, line.installment) for line in statement.lines] == [
        ("Lentes", _clp(30_000), 1),
        ("Pago", _clp(-50_000), 1),
    ]
    assert statement.total == _clp(30_000) == _status(services, card).billed
    assert (statement.has_previous, statement.has_next) == (True, True)


def test_the_statements_to_come_only_have_installments(services, card, buy) -> None:
    buy(date(2026, 12, 1), 90_000, 3, text="Lentes")
    following = services.cards.get_statement(card, date(2027, 2, 10))
    assert (following.is_closed, following.previous_balance) == (False, None)
    assert [(line.installment, line.installments) for line in following.lines] == [(3, 3)]
    assert (following.total, following.has_next) == (_clp(30_000), False)
    first = services.cards.get_statement(card, date(2026, 1, 1))
    assert (first.lines, first.total, first.has_previous) == ((), _clp(0), False)


def test_every_statement_starts_with_the_total_of_the_one_before(
    services, card_input, bank, category
) -> None:
    card = services.accounts.create(replace(card_input, initial_balance=Decimal(-25_000))).id
    for month in range(1, 13):
        for day, amount, installments in ((7, 10_000 + month, None), (26, 33_333, 4)):
            services.movements.create(
                MovementInput(
                    card,
                    MovementKind.EXPENSE,
                    Decimal(amount),
                    date(2026, month, day),
                    category_id=category,
                    installments=installments,
                )
            )
        services.transfers.create(
            TransferInput(bank, card, Decimal(20_000), date(2026, month, 9), "Pago")
        )
    previous = services.cards.get_statement(card, date(2026, 1, 1))
    for month in range(2, 14):
        day = Period(2026, 1).shift(month - 1).start
        statement = services.cards.get_statement(card, day)
        assert statement.previous_balance == previous.total
        previous = statement
