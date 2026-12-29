from __future__ import annotations

from collections.abc import Iterable, Mapping
from datetime import date
from decimal import Decimal

from money_console.application.budget_service import build_budget_period
from money_console.application.card_service import review_cards
from money_console.application.dto import (
    AccountDTO,
    DashboardDTO,
    FixedExpenseDTO,
    InsightsDTO,
    OverviewDTO,
    PlanProgressDTO,
    UpcomingDTO,
)
from money_console.application.goal_service import build_goals
from money_console.application.period_totals import (
    ConvertedMovements,
    PeriodConverter,
    convert_movements,
    total_by_category,
    total_by_group,
    total_by_month,
)
from money_console.application.plan_service import follow_plan, select_expenses
from money_console.application.ports import (
    DatedAmount,
    MovementTotal,
    UnitOfWork,
    UnitOfWorkFactory,
)
from money_console.application.recurring_service import list_upcoming
from money_console.domain.account import Account
from money_console.domain.budget import DEFAULT_ALERT_THRESHOLD
from money_console.domain.category import Category
from money_console.domain.enums import CurrencyUnit, MovementKind, RecurringKind
from money_console.domain.money import Money, round_to_unit
from money_console.domain.monthly_plan import MonthlyPlan
from money_console.domain.period import Period, business_today

OVERVIEW_MONTHS = 6
TOP_CATEGORIES = 4


class DashboardService:
    def __init__(self, uow_factory: UnitOfWorkFactory) -> None:
        self._uow_factory = uow_factory

    def get(
        self,
        currency: CurrencyUnit = CurrencyUnit.CLP,
        *,
        alert_threshold: int = DEFAULT_ALERT_THRESHOLD,
    ) -> DashboardDTO:
        """Return the home page, calculating the balances only once."""
        today = business_today()
        current = Period(today.year, today.month)
        with self._uow_factory() as uow:
            accounts = uow.accounts.list_all()
            net_totals = uow.movements.net_totals_by_account()
            goals = build_goals(uow, accounts, net_totals)
            totals = uow.movements.period_totals(
                current.shift(1 - OVERVIEW_MONTHS).start, current.end
            )
            converter = PeriodConverter(uow)
            overview, movements = _build_overview(
                converter, accounts, net_totals, totals, currency, today
            )
            categories = {category.id: category for category in uow.categories.list_all()}
            budgets = build_budget_period(uow, current, alert_threshold, categories)
            cards = review_cards(uow, accounts, net_totals, today)
            upcoming = list_upcoming(uow, accounts, categories.values(), cards, today)
            plans = uow.plans.find([current.shift(-1), current])
            return DashboardDTO(
                overview=overview,
                insights=_build_insights(movements, categories, currency, today),
                budgets=budgets.budgets,
                goals=tuple(goal for goal in goals if goal.is_open),
                upcoming=upcoming,
                plan=(
                    _build_plan(uow, converter, plans[current], totals, upcoming, today)
                    if current in plans
                    else None
                ),
                lacks_plan=bool(plans) and current not in plans,
            )


def _build_plan(
    uow: UnitOfWork,
    converter: PeriodConverter,
    plan: MonthlyPlan,
    totals: Iterable[MovementTotal],
    upcoming: Iterable[UpcomingDTO],
    today: date,
) -> PlanProgressDTO:
    period = plan.period
    pending = [
        FixedExpenseDTO(entry.name, entry.due_on, entry.amount, is_paid=False)
        for entry in upcoming
        if entry.kind is RecurringKind.EXPENSE and entry.due_on <= period.end
    ]
    paid = uow.recurring.paid_expenses(period.start, period.end)
    return follow_plan(converter, plan, select_expenses(totals, period), paid, pending, today)


def _build_overview(
    converter: PeriodConverter,
    accounts: Iterable[Account],
    net_totals: Mapping[int, Decimal],
    totals: Iterable[MovementTotal],
    currency: CurrencyUnit,
    today: date,
) -> tuple[OverviewDTO, list[ConvertedMovements]]:
    """Return balances valued with the latest rates and the evolution of recent months."""
    current = Period(today.year, today.month)
    first = current.shift(1 - OVERVIEW_MONTHS)
    items = [
        item
        for item in (
            AccountDTO.from_entity(account, net_totals.get(account.id, Decimal(0)))
            for account in accounts
        )
        if item.is_active or not item.balance.is_zero
    ]
    balances = [DatedAmount(amount=item.balance, occurred_on=today) for item in items]
    assets = converter.total((b for b in balances if b.amount.is_positive), currency)
    debts = converter.total((b for b in balances if b.amount.is_negative), currency)
    movements, missing = convert_movements(converter, totals, currency)
    overview = OverviewDTO(
        accounts=tuple(items),
        total=assets.total + debts.total,
        assets=assets.total,
        debts=debts.total,
        months=total_by_month(movements, first, current, currency),
        missing_rates=frozenset(
            money.unit for money in (*assets.unconverted, *debts.unconverted, *missing)
        ),
    )
    return overview, movements


def _build_insights(
    movements: Iterable[ConvertedMovements],
    categories: Mapping[int, Category],
    currency: CurrencyUnit,
    today: date,
) -> InsightsDTO:
    month = Period(today.year, today.month)
    before = month.shift(-1)
    # The same day of the previous month, or its last one when it is shorter.
    limit = min(today.day, before.end.day)
    zero = Money(Decimal(0), currency)
    totals = {MovementKind.INCOME: zero, MovementKind.EXPENSE: zero}
    previous = dict(totals)
    current = []
    for movement in movements:
        day, kind = movement.source.occurred_on, movement.source.kind
        if kind not in totals:
            continue
        if month.start <= day <= month.end:
            totals[kind] += movement.amount
            current.append(movement)
        elif before.start <= day <= before.end and day.day <= limit:
            previous[kind] += movement.amount
    income, expense = totals[MovementKind.INCOME], totals[MovementKind.EXPENSE]
    spent_by_category = total_by_category(current, categories, expense)
    return InsightsDTO(
        previous_income=previous[MovementKind.INCOME],
        previous_expense=previous[MovementKind.EXPENSE],
        daily_expense=Money(round_to_unit(expense.amount / today.day, currency), currency),
        savings_rate=(
            (income.amount - expense.amount) * 100 / income.amount if income.is_positive else None
        ),
        groups=total_by_group(current, categories, expense),
        categories=spent_by_category[:TOP_CATEGORIES],
    )
