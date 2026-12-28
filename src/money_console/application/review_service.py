from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass, replace
from datetime import date

from money_console.application.dto import PeriodSummaryDTO, ReviewDTO, ReviewPeriodDTO
from money_console.application.errors import NotFoundError, ValidationError
from money_console.application.period_totals import PeriodConverter, calculate_budget_actuals
from money_console.application.ports import (
    DatedAmount,
    MovementTotal,
    UnitOfWork,
    UnitOfWorkFactory,
)
from money_console.domain.category import Category
from money_console.domain.enums import (
    AllocationDirection,
    CurrencyUnit,
    KakeiboGroup,
    MovementKind,
)
from money_console.domain.kakeibo_review import KakeiboReview
from money_console.domain.period import Period
from money_console.domain.savings_goal import GoalAllocation


@dataclass(frozen=True, slots=True)
class ReviewInput:
    """Answers to the fixed template; at least one is required."""

    reviewed_on: date
    summary: str = ""
    what_worked: str = ""
    what_to_improve: str = ""
    savings_reflection: str = ""


@dataclass(frozen=True, slots=True)
class _Months:
    """What the compared months need, read once for both."""

    categories: Mapping[int, Category]
    totals: Sequence[MovementTotal]
    allocations: Sequence[GoalAllocation]
    converter: PeriodConverter


class ReviewService:
    def __init__(self, uow_factory: UnitOfWorkFactory) -> None:
        self._uow_factory = uow_factory

    def save(self, period: Period, data: ReviewInput) -> ReviewDTO:
        """Write the review of a month, or edit it when it already exists."""
        if period > Period.current():
            raise ValidationError("No puedes revisar un mes que aún no empieza.")
        with self._uow_factory() as uow:
            current = uow.reviews.get_by_period(period)
            answers = asdict(data)
            review = (
                KakeiboReview(period=period, **answers)
                if current is None
                else replace(current, **answers)
            )
            result = ReviewDTO.from_entity(uow.reviews.save(review))
            uow.commit()
        return result

    def delete(self, period: Period) -> None:
        with self._uow_factory() as uow:
            review = uow.reviews.get_by_period(period)
            if review is None:
                raise NotFoundError("Ese mes no tiene una revisión.")
            uow.reviews.delete(review)
            uow.commit()

    def list_all(self) -> tuple[ReviewDTO, ...]:
        """Return every review, the most recent month first."""
        with self._uow_factory() as uow:
            return tuple(ReviewDTO.from_entity(review) for review in uow.reviews.list_all())

    def get_period(
        self, period: Period, currency: CurrencyUnit = CurrencyUnit.CLP
    ) -> ReviewPeriodDTO:
        """Return the review of a month and its figures next to those of the previous one."""
        with self._uow_factory() as uow:
            review = uow.reviews.get_by_period(period)
            plan = uow.plans.find([period]).get(period)
            previous = period.shift(-1)
            months = _Months(
                categories={category.id: category for category in uow.categories.list_all()},
                totals=uow.movements.period_totals(previous.start, period.end),
                allocations=uow.goals.list_allocations(
                    start_date=previous.start, end_date=period.end
                ),
                converter=PeriodConverter(uow),
            )
            months.converter.load_rates(months.totals, currency)
            return ReviewPeriodDTO(
                period=period,
                review=ReviewDTO.from_entity(review) if review else None,
                current=self._summarize(uow, period, currency, months),
                previous=self._summarize(uow, previous, currency, months),
                planned_savings=plan.savings_target if plan else None,
            )

    @staticmethod
    def _summarize(
        uow: UnitOfWork, period: Period, currency: CurrencyUnit, months: _Months
    ) -> PeriodSummaryDTO:
        converter, categories = months.converter, months.categories
        totals = [
            total for total in months.totals if period.start <= total.occurred_on <= period.end
        ]
        income = converter.total(
            (total for total in totals if total.kind is MovementKind.INCOME), currency
        )
        expense = converter.total(
            (total for total in totals if total.kind is MovementKind.EXPENSE), currency
        )
        by_group = {
            group: converter.total(
                (
                    total
                    for total in totals
                    if total.kind is MovementKind.EXPENSE
                    and categories[total.category_id].kakeibo_group is group
                ),
                currency,
            ).total
            for group in KakeiboGroup
        }
        goal_savings = converter.total(
            (
                DatedAmount(
                    amount=(
                        allocation.amount
                        if allocation.direction is AllocationDirection.CONTRIBUTION
                        else -allocation.amount
                    ),
                    occurred_on=allocation.occurred_on,
                )
                for allocation in months.allocations
                if period.start <= allocation.occurred_on <= period.end
            ),
            currency,
        )
        budgets = uow.budgets.list_by_period(period)
        actuals = calculate_budget_actuals(budgets, totals, categories, converter)
        return PeriodSummaryDTO(
            period=period,
            income=income.total,
            expense=expense.total,
            net=income.total - expense.total,
            expense_by_group=by_group,
            goal_savings=goal_savings.total,
            budget_count=len(budgets),
            exceeded_budgets=sum(
                actuals[budget.id].total.amount > budget.planned_amount.amount for budget in budgets
            ),
            missing_rates=frozenset(
                money.unit
                for result in (income, expense, goal_savings, *actuals.values())
                for money in result.unconverted
            ),
        )
