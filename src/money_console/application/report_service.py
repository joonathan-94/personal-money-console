from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable, Mapping
from datetime import UTC, datetime
from decimal import Decimal

from money_console.application.dto import (
    CategoryTotalDTO,
    GoalTotalDTO,
    GroupTotalDTO,
    ReportDTO,
)
from money_console.application.errors import NotFoundError, ValidationError
from money_console.application.period_totals import (
    ConvertedMovements,
    PeriodConverter,
    convert_movements,
    total_by_month,
)
from money_console.application.ports import (
    ReportFilter,
    UnitOfWork,
    UnitOfWorkFactory,
)
from money_console.domain.category import Category
from money_console.domain.enums import CurrencyUnit, GoalStatus, KakeiboGroup, MovementKind
from money_console.domain.money import Money
from money_console.domain.period import Period
from money_console.domain.rate_snapshot import RateSnapshot
from money_console.domain.savings_goal import GoalProgressCalculator

MAX_REPORT_MONTHS = 120


class ReportService:
    def __init__(self, uow_factory: UnitOfWorkFactory) -> None:
        self._uow_factory = uow_factory

    def generate(
        self, criteria: ReportFilter, currency: CurrencyUnit = CurrencyUnit.CLP
    ) -> ReportDTO:
        """Build a report with the rates of each date, listing the ones it used."""
        first = Period(criteria.start_date.year, criteria.start_date.month)
        last = Period(criteria.end_date.year, criteria.end_date.month)
        if criteria.start_date > criteria.end_date:
            raise ValidationError("La fecha inicial no puede ser posterior a la final.")
        if last >= first.shift(MAX_REPORT_MONTHS):
            raise ValidationError(f"El reporte admite hasta {MAX_REPORT_MONTHS // 12} años.")

        with self._uow_factory() as uow:
            account = category = None
            if criteria.account_id is not None:
                account = uow.accounts.get_by_id(criteria.account_id)
                if account is None:
                    raise NotFoundError(f"La cuenta {criteria.account_id} no existe.")
            if criteria.category_id is not None:
                category = uow.categories.get_by_id(criteria.category_id)
                if category is None:
                    raise NotFoundError(f"La categoría {criteria.category_id} no existe.")
            categories = {item.id: item for item in uow.categories.list_all()}
            totals = uow.movements.period_totals(
                criteria.start_date,
                criteria.end_date,
                account_id=criteria.account_id,
                category_id=criteria.category_id,
                kakeibo_group=criteria.kakeibo_group,
            )
            converter = PeriodConverter(uow)
            movements, missing = convert_movements(converter, totals, currency)
            goals = () if criteria.is_expense_only else self._get_goals(uow, criteria)

        months = total_by_month(movements, first, last, currency)
        income = sum((month.income for month in months), Money(Decimal(0), currency))
        expense = sum((month.expense for month in months), Money(Decimal(0), currency))
        return ReportDTO(
            criteria=criteria,
            account_name=account.name if account else None,
            category_name=category.name if category else None,
            currency=currency,
            generated_at=datetime.now(UTC),
            income=income,
            expense=expense,
            net=income - expense,
            months=months,
            groups=self._by_group(movements, categories, expense),
            categories=self._by_category(movements, categories, expense),
            goals=goals,
            rates=tuple(
                RateSnapshot.from_rate(rate)
                for rate in sorted(
                    converter.rates_used, key=lambda r: (r.rate_type, r.effective_date, r.id)
                )
            ),
            unconverted=missing,
        )

    @staticmethod
    def _by_group(
        movements: Iterable[ConvertedMovements], categories: Mapping[int, Category], expense: Money
    ) -> tuple[GroupTotalDTO, ...]:
        totals = {group: Money(Decimal(0), expense.unit) for group in KakeiboGroup}
        for movement in movements:
            if movement.source.kind is MovementKind.EXPENSE:
                totals[categories[movement.source.category_id].kakeibo_group] += movement.amount
        return tuple(
            GroupTotalDTO(group, amount, _share(amount, expense))
            for group, amount in totals.items()
        )

    @staticmethod
    def _by_category(
        movements: Iterable[ConvertedMovements], categories: Mapping[int, Category], expense: Money
    ) -> tuple[CategoryTotalDTO, ...]:
        zero = Money(Decimal(0), expense.unit)
        totals: defaultdict[int, Money] = defaultdict(lambda: zero)
        for movement in movements:
            if movement.source.kind is MovementKind.EXPENSE:
                totals[movement.source.category_id] += movement.amount
        ordered = sorted(
            totals.items(), key=lambda item: (-item[1].amount, categories[item[0]].name)
        )
        return tuple(
            CategoryTotalDTO(
                id=category_id,
                name=categories[category_id].name,
                kakeibo_group=categories[category_id].kakeibo_group,
                amount=amount,
                percent=_share(amount, expense),
            )
            for category_id, amount in ordered
        )

    @staticmethod
    def _get_goals(uow: UnitOfWork, criteria: ReportFilter) -> tuple[GoalTotalDTO, ...]:
        """Return what each goal had saved at the end of the report."""
        goals = [
            goal
            for goal in uow.goals.list_all()
            if goal.status is not GoalStatus.ARCHIVED
            and criteria.account_id in (None, goal.account_id)
        ]
        allocations = uow.goals.list_allocations(
            [goal.id for goal in goals], end_date=criteria.end_date
        )
        result = []
        for goal in goals:
            progress = GoalProgressCalculator.calculate(
                goal.target_amount,
                (allocation for allocation in allocations if allocation.goal_id == goal.id),
            )
            result.append(
                GoalTotalDTO(
                    goal.id, goal.name, goal.target_amount, progress.saved, progress.percent
                )
            )
        return tuple(result)


def _share(amount: Money, total: Money) -> Decimal:
    return amount.amount * 100 / total.amount if not total.is_zero else Decimal(0)
