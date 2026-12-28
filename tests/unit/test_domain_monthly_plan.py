from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from money_console.domain.enums import CurrencyUnit
from money_console.domain.money import Money
from money_console.domain.monthly_plan import (
    MonthlyPlan,
    MonthlyPlanValidationError,
    guide_spending,
    months_covered,
    project_expense,
)
from money_console.domain.period import Period


def clp(amount: int) -> Money:
    return Money(Decimal(amount), CurrencyUnit.CLP)


@pytest.mark.parametrize(
    ("income", "savings"),
    [
        (clp(0), clp(0)),
        (clp(-1), clp(-2)),
        (clp(100), clp(-1)),
        (clp(100), clp(101)),
        (clp(100), Money(Decimal(10), CurrencyUnit.USD)),
    ],
)
def test_invalid_plans(income, savings) -> None:
    with pytest.raises(MonthlyPlanValidationError):
        MonthlyPlan(Period(2026, 12), income, savings)


def test_all_or_nothing_can_be_saved() -> None:
    for savings in (0, 100):
        assert MonthlyPlan(Period(2026, 12), clp(100), clp(savings)).savings_target == clp(savings)


@pytest.mark.parametrize(
    ("today", "remaining", "spent_today", "expected"),
    [
        # Wednesday, 16 days left: 558.000 / 16 = 34.875 a day, five of them up to Sunday.
        (date(2026, 12, 16), 538_000, 20_000, (14_875, 154_375, date(2026, 12, 20), 16)),
        # On Sunday, the week is today.
        (date(2026, 12, 20), 120_000, 0, (10_000, 10_000, date(2026, 12, 20), 12)),
        # The month ends before the week, also when it is the year that ends.
        (date(2026, 12, 28), 40_000, 0, (10_000, 40_000, date(2026, 12, 31), 4)),
        (date(2026, 12, 31), 5_000, 1_000, (5_000, 5_000, date(2026, 12, 31), 1)),
        (date(2026, 2, 1), 28_000, 0, (1_000, 1_000, date(2026, 2, 1), 28)),
        (date(2028, 2, 1), 29_000, 0, (1_000, 6_000, date(2028, 2, 6), 29)),
        # Rounded down: 100 / 3 is 33, and what is left over waits for the last day.
        (date(2026, 12, 29), 100, 0, (33, 100, date(2026, 12, 31), 3)),
        # Spending more than today's share leaves it below zero, but not the week.
        (date(2026, 12, 28), 28_000, 12_000, (-2_000, 28_000, date(2026, 12, 31), 4)),
        (date(2026, 12, 28), -10, 0, (-3, -10, date(2026, 12, 31), 4)),
    ],
)
def test_what_is_left_is_shared_among_the_days(today, remaining, spent_today, expected) -> None:
    guide = guide_spending(clp(remaining), clp(spent_today), today)
    assert (guide.today.amount, guide.week.amount, guide.week_end, guide.days_left) == expected


def test_shares_keep_the_cents_of_the_currency() -> None:
    dollars = CurrencyUnit.USD
    guide = guide_spending(
        Money(Decimal("10.00"), dollars), Money(Decimal(0), dollars), date(2026, 12, 29)
    )
    assert guide.today.amount == Decimal("3.33")


def test_projection() -> None:
    fixed = clp(432_000)
    assert project_expense(fixed, clp(50_000), clp(0), date(2026, 12, 6)) is None
    # 120.000 in 16 of 31 days are 232.500 in the whole month.
    assert project_expense(fixed, clp(120_000), clp(0), date(2026, 12, 16)) == clp(664_500)
    assert project_expense(fixed, clp(120_000), clp(500), date(2026, 12, 16)) == clp(665_000)
    # On the last day there is nothing left to estimate.
    assert project_expense(fixed, clp(1_001), clp(0), date(2026, 2, 28)) == clp(433_001)


def test_months_covered() -> None:
    assert months_covered(clp(900), clp(300)) == 3
    assert months_covered(clp(-900), clp(300)) == 0
    assert months_covered(clp(900), clp(0)) is None
