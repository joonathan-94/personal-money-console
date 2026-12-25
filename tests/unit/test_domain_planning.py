from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from money_console.domain.budget import Budget, BudgetProgressCalculator, BudgetValidationError
from money_console.domain.enums import (
    AllocationDirection,
    BudgetAlert,
    CurrencyUnit,
    GoalStatus,
    KakeiboGroup,
)
from money_console.domain.money import Money
from money_console.domain.period import Period, PeriodError
from money_console.domain.savings_goal import (
    GoalAllocation,
    GoalProgressCalculator,
    SavingsGoal,
    SavingsGoalValidationError,
)

PERIOD = Period(2024, 2)


def clp(amount: int) -> Money:
    return Money(Decimal(amount), CurrencyUnit.CLP)


def test_period_limits_and_navigation() -> None:
    assert Period.parse("2024-02") == PERIOD
    assert str(PERIOD) == "2024-02"
    assert (PERIOD.start, PERIOD.end) == (date(2024, 2, 1), date(2024, 2, 29))
    assert PERIOD.shift(-2) == Period(2023, 12)
    assert PERIOD.shift(11) == Period(2025, 1)
    assert Period(2023, 12) < PERIOD


@pytest.mark.parametrize("text", ["2024-13", "2024-00", "2024-2", "0000-01", "febrero"])
def test_invalid_periods(text: str) -> None:
    with pytest.raises(PeriodError):
        Period.parse(text)


def test_budget_has_exactly_one_scope_and_a_positive_amount() -> None:
    for scope in ({}, {"kakeibo_group": KakeiboGroup.EXTRA, "category_id": 1}):
        with pytest.raises(BudgetValidationError):
            Budget(PERIOD, clp(100), **scope)
    with pytest.raises(BudgetValidationError):
        Budget(PERIOD, clp(0), category_id=1)


@pytest.mark.parametrize(
    ("actual", "percent", "alert"),
    [
        (0, "0", BudgetAlert.NONE),
        (799, "79.9", BudgetAlert.NONE),
        (800, "80", BudgetAlert.NEAR_LIMIT),
        (1000, "100", BudgetAlert.NEAR_LIMIT),
        (1001, "100.1", BudgetAlert.EXCEEDED),
    ],
)
def test_budget_progress(actual: int, percent: str, alert: BudgetAlert) -> None:
    progress = BudgetProgressCalculator.calculate(clp(1000), clp(actual), 80)
    assert progress.remaining == clp(1000 - actual)
    assert (progress.percent, progress.alert) == (Decimal(percent), alert)


def test_goal_progress_and_status() -> None:
    def allocation(direction: AllocationDirection, amount: int) -> GoalAllocation:
        return GoalAllocation(1, direction, clp(amount), date(2026, 1, 1))

    contribution = allocation(AllocationDirection.CONTRIBUTION, 1200)
    withdrawal = allocation(AllocationDirection.WITHDRAWAL, 300)
    goal = SavingsGoal(" Viaje ", clp(1000))
    assert goal.name == "Viaje"

    progress = GoalProgressCalculator.calculate(goal.target_amount, [contribution])
    assert (progress.saved, progress.remaining, progress.percent) == (clp(1200), clp(0), 120)
    assert goal.update_achievement(progress.saved)
    assert goal.status is GoalStatus.ACHIEVED

    progress = GoalProgressCalculator.calculate(goal.target_amount, [contribution, withdrawal])
    assert (progress.saved, progress.remaining, progress.percent) == (clp(900), clp(100), 90)
    goal.close()
    assert not goal.update_achievement(progress.saved)
    assert goal.status is GoalStatus.CLOSED
    with pytest.raises(SavingsGoalValidationError):
        goal.check_allocation(contribution, None)
    goal.reopen(progress.saved)
    assert goal.status is GoalStatus.ACTIVE


def test_invalid_goals() -> None:
    for name, target in (("  ", 100), ("x" * 121, 100), ("Viaje", 0)):
        with pytest.raises(SavingsGoalValidationError):
            SavingsGoal(name, clp(target))
