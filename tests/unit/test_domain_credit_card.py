"""Every amount here was worked out by hand on a calendar."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from money_console.domain.credit_card import (
    CardEntry,
    CardTerms,
    CardValidationError,
    Statement,
    balance_before,
    first_day_needed,
    review_card,
)
from money_console.domain.enums import CurrencyUnit
from money_console.domain.money import Money


def clp(amount: int) -> Money:
    return Money(Decimal(amount), CurrencyUnit.CLP)


def bought(year: int, month: int, day: int, amount: int, installments: int = 1) -> CardEntry:
    return CardEntry(date(year, month, day), clp(amount), installments)


def paid(year: int, month: int, day: int, amount: int) -> CardEntry:
    return CardEntry(date(year, month, day), clp(-amount))


def owed(*entries: CardEntry) -> Money:
    return sum((entry.amount for entry in entries), start=clp(0))


CARD = CardTerms(closing_day=25, due_day=10)


@pytest.mark.parametrize(
    ("closing_day", "due_day", "bought_on", "expected"),
    [
        # The day of the closing still goes in, the next one does not.
        (25, 10, date(2026, 12, 25), (date(2026, 11, 26), date(2026, 12, 25), date(2027, 1, 10))),
        (25, 10, date(2026, 12, 26), (date(2026, 12, 26), date(2027, 1, 25), date(2027, 2, 10))),
        # Paid in the same month that it closes.
        (5, 20, date(2026, 3, 1), (date(2026, 2, 6), date(2026, 3, 5), date(2026, 3, 20))),
        # Short months, also in a leap year.
        (31, 15, date(2026, 2, 10), (date(2026, 2, 1), date(2026, 2, 28), date(2026, 3, 15))),
        (31, 15, date(2028, 2, 29), (date(2028, 2, 1), date(2028, 2, 29), date(2028, 3, 15))),
        (30, 31, date(2026, 4, 30), (date(2026, 3, 31), date(2026, 4, 30), date(2026, 4, 30))),
        (31, 31, date(2026, 1, 31), (date(2026, 1, 1), date(2026, 1, 31), date(2026, 2, 28))),
    ],
)
def test_each_purchase_belongs_to_one_statement(closing_day, due_day, bought_on, expected) -> None:
    assert CardTerms(closing_day, due_day).statement_of(bought_on) == Statement(*expected)


def test_statements_follow_one_another_without_gaps() -> None:
    for closing_day in range(1, 32):
        terms = CardTerms(closing_day, 10)
        statement = terms.statement_of(date(2027, 12, 1))
        for _ in range(16):
            following = terms.shift(statement, 1)
            assert (following.start - statement.closing).days == 1
            assert terms.statement_of(following.start) == following
            assert terms.shift(following, -1) == statement
            statement = following


@pytest.mark.parametrize("terms", [(0, 10), (25, 32), (25, 10, clp(0)), (25, 10, None, Decimal(0))])
def test_impossible_terms_are_rejected(terms) -> None:
    with pytest.raises(CardValidationError):
        CardTerms(*terms)


def test_only_what_closed_must_be_paid() -> None:
    entries = [bought(2026, 12, 20, 40_000), bought(2026, 12, 27, 15_000)]
    status = review_card(CARD, owed(*entries), entries, date(2026, 12, 28))
    assert (status.billed, status.to_pay) == (clp(40_000), clp(40_000))
    assert (status.next_amount, status.later) == (clp(15_000), clp(0))
    assert (status.last.closing, status.pay_by) == (date(2026, 12, 25), date(2027, 1, 10))


def test_a_purchase_of_the_closing_day_waits_until_it_ends() -> None:
    entries = [bought(2026, 12, 25, 40_000)]
    assert review_card(CARD, clp(40_000), entries, date(2026, 12, 25)).to_pay == clp(0)
    assert review_card(CARD, clp(40_000), entries, date(2026, 12, 26)).to_pay == clp(40_000)


def test_installments_ask_for_a_part_each_month_and_add_up() -> None:
    purchase = bought(2026, 11, 10, 100_000, 3)
    first = CARD.statement_of(purchase.occurred_on)
    asked = [purchase.asked_in(CARD, CARD.shift(first, months)) for months in range(-1, 4)]
    # What does not divide goes in the first one.
    assert asked == [None, (1, clp(33_334)), (2, clp(33_333)), (3, clp(33_333)), None]

    status = review_card(CARD, clp(100_000), [purchase], date(2026, 11, 28))
    assert (status.to_pay, status.next_amount) == (clp(33_334), clp(33_333))
    assert status.later == clp(33_333)


def test_installments_keep_the_cents() -> None:
    purchase = CardEntry(date(2026, 11, 10), Money(Decimal("100.00"), CurrencyUnit.USD), 3)
    first = CARD.statement_of(purchase.occurred_on)
    parts = [purchase.asked_in(CARD, CARD.shift(first, n))[1].amount for n in range(3)]
    assert parts == [Decimal("33.34"), Decimal("33.33"), Decimal("33.33")]


def test_payments_go_first_to_what_is_older() -> None:
    entries = [
        bought(2026, 11, 20, 50_000),
        bought(2026, 12, 15, 30_000),
        bought(2026, 12, 27, 5_000),
        paid(2026, 12, 27, 60_000),
    ]
    status = review_card(CARD, owed(*entries), entries, date(2026, 12, 28))
    # The latest statement asked for 80.000: nothing had been paid until it closed.
    assert (status.billed, status.to_pay) == (clp(80_000), clp(20_000))
    assert status.next_amount == clp(5_000)
    assert status.pay_by == date(2027, 1, 10), "The payment covered the November statement."


def test_an_unpaid_statement_is_late() -> None:
    entries = [bought(2026, 11, 20, 50_000), bought(2026, 12, 15, 30_000)]
    status = review_card(CARD, clp(80_000), entries, date(2026, 12, 28))
    assert (status.to_pay, status.pay_by) == (clp(80_000), date(2026, 12, 10))
    entries = [bought(2026, 12, 15, 30_000)]
    status = review_card(CARD, clp(30_000), entries, date(2027, 1, 11))
    assert (status.to_pay, status.pay_by) == (clp(30_000), date(2027, 1, 10))


def test_paying_in_advance_lowers_the_next_statement() -> None:
    entries = [
        bought(2026, 12, 20, 40_000),
        bought(2026, 12, 27, 15_000),
        paid(2026, 12, 28, 50_000),
    ]
    status = review_card(CARD, clp(5_000), entries, date(2026, 12, 28))
    assert (status.to_pay, status.next_amount, status.later) == (clp(0), clp(5_000), clp(0))

    entries.append(paid(2026, 12, 28, 20_000))
    status = review_card(CARD, clp(-15_000), entries, date(2026, 12, 28))
    assert (status.to_pay, status.next_amount, status.debt) == (clp(0), clp(0), clp(-15_000))


def test_limit_and_minimum_payment() -> None:
    terms = CardTerms(25, 10, credit_limit=clp(500_000), minimum_percent=Decimal(5))
    entries = [bought(2026, 12, 20, 90_000, 3), bought(2026, 12, 21, 70_000)]
    status = review_card(terms, clp(160_000), entries, date(2026, 12, 28))
    # The whole purchase takes up the limit, although only one installment was asked for.
    assert (status.billed, status.available) == (clp(100_000), clp(340_000))
    assert status.minimum == clp(5_000)

    entries.append(paid(2026, 12, 27, 3_000))
    assert review_card(terms, clp(157_000), entries, date(2026, 12, 28)).minimum == clp(2_000)
    entries.append(paid(2026, 12, 27, 50_000))
    assert review_card(terms, clp(107_000), entries, date(2026, 12, 28)).minimum == clp(0)


def test_recent_movements_are_enough() -> None:
    """The result must not change when what is older only counts through the debt."""
    entries = [
        *(bought(2026, month, 5, 10_000 + month) for month in range(1, 13)),
        *(paid(2026, month, 9, 9_000) for month in range(2, 13)),
        bought(2026, 3, 8, 480_000, 12),
        bought(2026, 1, 8, 90_000, 2),
    ]
    today = date(2026, 12, 28)
    assert first_day_needed(CARD, today) == date(2026, 11, 26)
    recent = [e for e in entries if e.occurred_on >= date(2026, 11, 26) or e.installments > 1]
    assert len(recent) == 4
    debt = owed(*entries)
    status = review_card(CARD, debt, recent, today)
    assert status == review_card(CARD, debt, entries, today)
    assert status.to_pay + status.next_amount + status.later == debt


def test_what_was_owed_when_a_statement_began() -> None:
    entries = [
        bought(2026, 10, 20, 50_000),
        paid(2026, 11, 8, 20_000),
        bought(2026, 11, 12, 60_000, 2),
        paid(2026, 12, 9, 40_000),
    ]
    december = CARD.statement_of(date(2026, 12, 1))
    # 50.000 - 20.000 + the first installment, before the payment of December.
    assert balance_before(CARD, owed(*entries), entries, december) == clp(60_000)
