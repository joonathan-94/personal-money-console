from __future__ import annotations

from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import date
from decimal import Decimal

from money_console.application.checks import check_date
from money_console.application.dto import (
    CushionDTO,
    FixedExpenseDTO,
    PlanPageDTO,
    PlanProgressDTO,
    PlanSuggestionDTO,
    ProjectionDTO,
)
from money_console.application.errors import NotFoundError
from money_console.application.period_totals import (
    ConvertedMovements,
    PeriodConverter,
    convert_movements,
)
from money_console.application.ports import (
    DatedAmount,
    MovementTotal,
    PaidExpense,
    UnitOfWork,
    UnitOfWorkFactory,
)
from money_console.application.recurring_service import list_open_dates, read_answers
from money_console.domain.account import Account
from money_console.domain.category import Category
from money_console.domain.enums import (
    AccountType,
    CurrencyUnit,
    KakeiboGroup,
    MovementKind,
    RecurringKind,
)
from money_console.domain.money import Money, round_to_unit
from money_console.domain.monthly_plan import (
    MonthlyPlan,
    guide_spending,
    months_covered,
    project_expense,
)
from money_console.domain.period import Period, business_today
from money_console.domain.recurring import RecurringItem

CUSHION_MONTHS = 6
# A month whose records begin later says too little about what a month costs.
LAST_FIRST_DAY = 7


@dataclass(frozen=True, slots=True)
class PlanInput:
    expected_income: Decimal
    savings_target: Decimal
    currency: CurrencyUnit = CurrencyUnit.CLP


class PlanService:
    """The plan of a month, how it goes, and how long the money would last."""

    def __init__(self, uow_factory: UnitOfWorkFactory) -> None:
        self._uow_factory = uow_factory

    def save(self, period: Period, data: PlanInput) -> None:
        """Write the plan of a month, or change it when it already exists."""
        check_date(period.start)
        income = Money(data.expected_income, data.currency)
        savings = Money(data.savings_target, data.currency)
        with self._uow_factory() as uow:
            current = uow.plans.find([period]).get(period)
            uow.plans.save(
                MonthlyPlan(period, income, savings)
                if current is None
                else replace(current, expected_income=income, savings_target=savings)
            )
            uow.commit()

    def delete(self, period: Period) -> None:
        with self._uow_factory() as uow:
            plan = uow.plans.find([period]).get(period)
            if plan is None:
                raise NotFoundError("Ese mes no tiene un plan.")
            uow.plans.delete(plan)
            uow.commit()

    def get_period(self, period: Period, currency: CurrencyUnit = CurrencyUnit.CLP) -> PlanPageDTO:
        """Return the month in the currency of its plan, or in `currency` without one."""
        today = business_today()
        current = Period(today.year, today.month)
        first = current.shift(-CUSHION_MONTHS)
        with self._uow_factory() as uow:
            plan = uow.plans.find([period]).get(period)
            unit = plan.expected_income.unit if plan else currency
            accounts = uow.accounts.list_all()
            categories = {category.id: category for category in uow.categories.list_all()}
            recent = uow.movements.period_totals(first.start, current.end)
            totals = (
                recent
                if first <= period <= current
                else uow.movements.period_totals(period.start, period.end)
            )
            items = uow.recurring.list_all(active_only=True)
            pending = _list_pending(items, read_answers(uow, items, today), period, today)
            paid = uow.recurring.paid_expenses(period.start, period.end)
            converter = PeriodConverter(uow)
            month = _measure(converter, select_expenses(totals, period), paid, pending, unit, today)
            cushion = _build_cushion(
                converter,
                _total_funds(accounts, uow.movements.net_totals_by_account(), today),
                recent,
                categories,
                current,
                unit,
            )
            return PlanPageDTO(
                period=period,
                currency=unit,
                plan=_follow(plan, month, today) if plan else None,
                suggestion=(
                    None if plan else _suggest(uow, converter, items, accounts, period, currency)
                ),
                fixed=_list_fixed(paid, pending),
                fixed_total=month.paid + month.pending,
                projection=_project(month, cushion, today) if period == current else None,
                cushion=cushion,
                missing_rates=month.missing_rates | cushion.missing_rates,
            )


@dataclass(frozen=True, slots=True)
class _Month:
    """The expenses of a month in one currency. The ones that repeat are the fixed ones."""

    paid: Money
    pending: Money
    spent: Money
    """Everything that was not fixed, whatever its date in the month."""
    spent_today: Money
    scheduled: Money
    missing_rates: frozenset[CurrencyUnit]


def select_expenses(totals: Iterable[MovementTotal], period: Period) -> list[MovementTotal]:
    return [
        total
        for total in totals
        if total.kind is MovementKind.EXPENSE and period.start <= total.occurred_on <= period.end
    ]


def follow_plan(
    converter: PeriodConverter,
    plan: MonthlyPlan,
    expenses: Sequence[MovementTotal],
    paid: Sequence[PaidExpense],
    pending: Sequence[FixedExpenseDTO],
    today: date,
) -> PlanProgressDTO:
    """Compare a plan with the expenses of its month."""
    unit = plan.expected_income.unit
    return _follow(plan, _measure(converter, expenses, paid, pending, unit, today), today)


def _measure(
    converter: PeriodConverter,
    expenses: Sequence[MovementTotal],
    paid: Sequence[PaidExpense],
    pending: Sequence[FixedExpenseDTO],
    unit: CurrencyUnit,
    today: date,
) -> _Month:
    waiting = [DatedAmount(amount=item.amount, occurred_on=item.day) for item in pending]
    converter.load_rates([*expenses, *paid, *waiting], unit)
    missing: set[CurrencyUnit] = set()

    def total(amounts: Iterable[DatedAmount]) -> Money:
        result = converter.total(amounts, unit)
        missing.update(money.unit for money in result.unconverted)
        return result.total

    def not_fixed(days: Collection[date]) -> Money:
        amount = total(e for e in expenses if e.occurred_on in days) - total(
            p for p in paid if p.occurred_on in days
        )
        # Rounding each conversion apart may leave a cent below zero.
        return max(amount, zero, key=lambda money: money.amount)

    zero = Money(Decimal(0), unit)
    every_day = {expense.occurred_on for expense in expenses}
    return _Month(
        paid=total(paid),
        pending=total(waiting),
        spent=not_fixed(every_day),
        spent_today=not_fixed({today}),
        scheduled=not_fixed({day for day in every_day if day > today}),
        missing_rates=frozenset(missing),
    )


def _follow(plan: MonthlyPlan, month: _Month, today: date) -> PlanProgressDTO:
    fixed = month.paid + month.pending
    available = plan.expected_income - plan.savings_target - fixed
    remaining = available - month.spent
    is_current = plan.period == Period(today.year, today.month)
    return PlanProgressDTO(
        period=plan.period,
        expected_income=plan.expected_income,
        savings_target=plan.savings_target,
        fixed=fixed,
        available=available,
        spent=month.spent,
        remaining=remaining,
        guide=guide_spending(remaining, month.spent_today, today) if is_current else None,
        missing_rates=month.missing_rates,
    )


def _list_pending(
    items: Iterable[RecurringItem],
    answers: Mapping[int, Collection[date]],
    period: Period,
    today: date,
) -> list[FixedExpenseDTO]:
    """Return the fixed expenses not registered yet, from the first one.

    The current month also has to pay for what is late. A past month waits for nothing.
    """
    current = Period(today.year, today.month)
    if period < current:
        return []
    return [
        FixedExpenseDTO(item.name, due_on, item.amount, is_paid=False)
        for item, due_on in list_open_dates(items, answers, today, period.end)
        if item.kind is RecurringKind.EXPENSE and (period == current or due_on >= period.start)
    ]


def _list_fixed(
    paid: Iterable[PaidExpense], pending: Iterable[FixedExpenseDTO]
) -> tuple[FixedExpenseDTO, ...]:
    return (
        *pending,
        *(FixedExpenseDTO(p.name, p.occurred_on, p.amount, is_paid=True) for p in paid),
    )


def _project(month: _Month, cushion: CushionDTO, today: date) -> ProjectionDTO:
    return ProjectionDTO(
        expense=project_expense(
            month.paid + month.pending, month.spent - month.scheduled, month.scheduled, today
        ),
        average=cushion.monthly_expense if cushion.months else None,
    )


def _total_funds(
    accounts: Iterable[Account], net_totals: Mapping[int, Decimal], today: date
) -> list[DatedAmount]:
    """Return the balance of every account; what is owed counts against."""
    return [
        DatedAmount(
            amount=Money(
                account.initial_balance.amount + net_totals.get(account.id, Decimal(0)),
                account.currency,
            ),
            occurred_on=today,
        )
        for account in accounts
    ]


def _build_cushion(
    converter: PeriodConverter,
    balances: Sequence[DatedAmount],
    recent: Iterable[MovementTotal],
    categories: Mapping[int, Category],
    current: Period,
    unit: CurrencyUnit,
) -> CushionDTO:
    """Compare the money of all the accounts with what the last complete months cost."""
    funds = converter.total(balances, unit)
    past = [total for total in recent if total.occurred_on < current.start]
    months = _count_complete_months(past, current)
    counted = [total for total in past if total.occurred_on >= current.shift(-months).start]
    movements, missing = convert_movements(
        converter, (total for total in counted if total.kind is MovementKind.EXPENSE), unit
    )

    def average(chosen: Iterable[ConvertedMovements]) -> Money:
        amount = sum((movement.amount.amount for movement in chosen), Decimal(0))
        return Money(round_to_unit(amount / max(months, 1), unit), unit)

    everything = average(movements)
    essential = average(
        movement
        for movement in movements
        if categories[movement.source.category_id].kakeibo_group is KakeiboGroup.SURVIVAL
    )
    return CushionDTO(
        funds=funds.total,
        months=months,
        monthly_essential=essential,
        monthly_expense=everything,
        essential_months=months_covered(funds.total, essential),
        total_months=months_covered(funds.total, everything),
        missing_rates=frozenset(money.unit for money in (*funds.unconverted, *missing)),
    )


def _count_complete_months(past: Sequence[MovementTotal], current: Period) -> int:
    """Count the months in a row, up to the last one, that were registered from the start."""
    if not past:
        return 0
    first_day = min(total.occurred_on for total in past)
    first = Period(first_day.year, first_day.month)
    if first_day.day > LAST_FIRST_DAY:
        first = first.shift(1)
    return (current.year - first.year) * 12 + current.month - first.month


def _suggest(
    uow: UnitOfWork,
    converter: PeriodConverter,
    items: Iterable[RecurringItem],
    accounts: Iterable[Account],
    period: Period,
    currency: CurrencyUnit,
) -> PlanSuggestionDTO:
    """Start from what repeats in the month and, without it, from the previous plan."""
    previous = uow.plans.get_last_before(period)
    unit = previous.expected_income.unit if previous else currency
    savings_accounts = {a.id for a in accounts if a.account_type is AccountType.SAVINGS}
    income, savings = [], []
    for item in items:
        if item.kind is RecurringKind.INCOME:
            chosen = income
        elif item.to_account_id in savings_accounts:
            chosen = savings
        else:
            continue
        for due_on in item.dates_from(period.start):
            if due_on > period.end:
                break
            chosen.append(DatedAmount(amount=item.amount, occurred_on=due_on))

    def choose(amounts: list[DatedAmount], fallback: Money | None) -> Money | None:
        total = converter.total(amounts, unit).total
        return total if total.is_positive else fallback

    return PlanSuggestionDTO(
        currency=unit,
        expected_income=choose(income, previous.expected_income if previous else None),
        savings_target=choose(savings, previous.savings_target if previous else None),
    )
