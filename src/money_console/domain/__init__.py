"""Domain layer: pure business rules and value objects."""

from __future__ import annotations

from money_console.domain.account import Account, AccountValidationError
from money_console.domain.balance_calculator import BalanceCalculator
from money_console.domain.budget import Budget, BudgetProgressCalculator, BudgetValidationError
from money_console.domain.category import Category, CategoryValidationError
from money_console.domain.conversion_service import CurrencyConversionService
from money_console.domain.enums import (
    AccountNature,
    AccountType,
    DomainError,
    KakeiboGroup,
    MovementDirection,
    MovementKind,
)
from money_console.domain.exchange_rate import ExchangeRate, ExchangeRateValidationError
from money_console.domain.kakeibo_review import KakeiboReview, KakeiboReviewValidationError
from money_console.domain.money import CurrencyUnit, Money, MoneyError
from money_console.domain.monthly_plan import MonthlyPlan, MonthlyPlanValidationError
from money_console.domain.movement import Movement, MovementValidationError
from money_console.domain.period import Period, PeriodError
from money_console.domain.rate_snapshot import RateSnapshot
from money_console.domain.recurring import (
    RecurringItem,
    RecurringValidationError,
    ResolvedDate,
)
from money_console.domain.savings_goal import (
    GoalAllocation,
    GoalProgressCalculator,
    SavingsGoal,
    SavingsGoalValidationError,
)
from money_console.domain.tag import Tag, TagValidationError
from money_console.domain.transfer import Transfer, TransferValidationError

__all__ = [
    "Account",
    "AccountNature",
    "AccountType",
    "AccountValidationError",
    "BalanceCalculator",
    "Budget",
    "BudgetProgressCalculator",
    "BudgetValidationError",
    "Category",
    "CategoryValidationError",
    "CurrencyConversionService",
    "CurrencyUnit",
    "DomainError",
    "ExchangeRate",
    "ExchangeRateValidationError",
    "GoalAllocation",
    "GoalProgressCalculator",
    "KakeiboGroup",
    "KakeiboReview",
    "KakeiboReviewValidationError",
    "Money",
    "MoneyError",
    "MonthlyPlan",
    "MonthlyPlanValidationError",
    "Movement",
    "MovementDirection",
    "MovementKind",
    "MovementValidationError",
    "Period",
    "PeriodError",
    "RateSnapshot",
    "RecurringItem",
    "RecurringValidationError",
    "ResolvedDate",
    "SavingsGoal",
    "SavingsGoalValidationError",
    "Tag",
    "TagValidationError",
    "Transfer",
    "TransferValidationError",
]
