"""What the user decides for a month, and what can be spent to keep it."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from decimal import ROUND_FLOOR, Decimal
from uuid import UUID, uuid4

from money_console.domain.enums import DomainError
from money_console.domain.money import Money, round_to_unit
from money_console.domain.period import Period

# With fewer days, a single purchase would change the whole estimate.
FIRST_PROJECTION_DAY = 7


class MonthlyPlanValidationError(DomainError):
    """Raised when a rule of a monthly plan fails."""


@dataclass(slots=True)
class MonthlyPlan:
    """Money expected for a month and how much of it to save. At most one per month."""

    period: Period
    expected_income: Money
    savings_target: Money
    id: int | None = None
    uuid: UUID = field(default_factory=uuid4)
    created_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    updated_at: datetime = field(default_factory=lambda: datetime.now(UTC))

    def __post_init__(self) -> None:
        if self.expected_income.unit is not self.savings_target.unit:
            raise MonthlyPlanValidationError("The income and the savings need the same currency.")
        if not self.expected_income.is_positive:
            raise MonthlyPlanValidationError("Los ingresos esperados deben ser mayores que cero.")
        if self.savings_target.is_negative:
            raise MonthlyPlanValidationError("El ahorro no puede ser negativo.")
        if self.savings_target.amount > self.expected_income.amount:
            raise MonthlyPlanValidationError(
                "El ahorro no puede ser mayor que los ingresos esperados."
            )


@dataclass(frozen=True, slots=True)
class SpendingGuide:
    """How much can still be spent. A negative amount says by how much it was exceeded."""

    today: Money
    week: Money
    week_end: date
    """Sunday or the last day of the month, whatever comes first."""
    days_left: int


def guide_spending(remaining: Money, spent_today: Money, today: date) -> SpendingGuide:
    """Share out what is left of the month evenly among the days to come.

    `remaining` already discounts what was spent today. Today's share is fixed at the start
    of the day, so every expense lowers it; tomorrow the rest is shared out again.
    """
    end = Period(today.year, today.month).end
    days_left = (end - today).days + 1
    week_end = min(today + timedelta(days=6 - today.weekday()), end)
    days_of_week = (week_end - today).days + 1
    at_dawn = remaining.amount + spent_today.amount

    def left(days: int) -> Money:
        # Rounded down: the shares never add up to more than there is.
        step = round_to_unit(Decimal(0), remaining.unit)
        share = (at_dawn * days / days_left).quantize(step, rounding=ROUND_FLOOR)
        return Money(share, remaining.unit) - spent_today

    return SpendingGuide(left(1), left(days_of_week), week_end, days_left)


def project_expense(fixed: Money, spent: Money, scheduled: Money, today: date) -> Money | None:
    """Estimate what the month will cost, or None while it is too early.

    `spent` is what was not fixed up to today and keeps its daily pace. `scheduled` was
    registered with a later date, so it is added as it is.
    """
    if today.day < FIRST_PROJECTION_DAY:
        return None
    days = Period(today.year, today.month).end.day
    pace = round_to_unit(spent.amount * days / today.day, spent.unit)
    return fixed + Money(pace, spent.unit) + scheduled


def months_covered(funds: Money, monthly_expense: Money) -> Decimal | None:
    """Return how many months the money lasts, or None when nothing is spent."""
    if not monthly_expense.is_positive:
        return None
    return max(funds.amount, Decimal(0)) / monthly_expense.amount
