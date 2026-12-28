"""Figures by period shared by the home page, budgets, reviews and reports."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable, Iterator, Mapping
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from money_console.application.dto import CategoryTotalDTO, GroupTotalDTO, MonthTotalDTO
from money_console.application.ports import DatedAmount, MovementTotal, UnitOfWork
from money_console.domain.budget import Budget
from money_console.domain.category import Category
from money_console.domain.conversion_service import CurrencyConversionService
from money_console.domain.enums import CurrencyUnit, KakeiboGroup, MovementKind
from money_console.domain.exchange_rate import ExchangeRate
from money_console.domain.money import Money
from money_console.domain.period import Period


@dataclass(frozen=True, slots=True)
class ConvertedTotal:
    """`unconverted` holds, per currency, what was left out because a rate is missing."""

    total: Money
    unconverted: tuple[Money, ...] = ()


class PeriodConverter:
    """Adds amounts in one currency, using the rate in force on the date of each one."""

    def __init__(self, uow: UnitOfWork) -> None:
        self._uow = uow
        self._effective: dict[tuple[CurrencyUnit, date], ExchangeRate | None] = {}
        self._recorded: dict[int, ExchangeRate] = {}
        self._used: dict[int, ExchangeRate] = {}

    @property
    def rates_used(self) -> tuple[ExchangeRate, ...]:
        return tuple(self._used.values())

    def load_rates(self, amounts: Iterable[DatedAmount], unit: CurrencyUnit) -> None:
        """Read at once every rate that converting the amounts will need."""
        dates: defaultdict[CurrencyUnit, set[date]] = defaultdict(set)
        recorded: set[int] = set()
        for item in amounts:
            if item.amount.unit is unit:
                continue
            if item.exchange_rate_id is not None and item.exchange_rate_id not in self._recorded:
                recorded.add(item.exchange_rate_id)
            for foreign in {item.amount.unit, unit} - {CurrencyUnit.CLP}:
                if (foreign, item.occurred_on) not in self._effective:
                    dates[foreign].add(item.occurred_on)
        if recorded:
            self._recorded |= self._uow.rates.get_many(recorded)
        for foreign, pending in dates.items():
            found = self._uow.rates.get_effective_rates(foreign, pending)
            self._effective |= {(foreign, day): found.get(day) for day in pending}

    def total(self, amounts: Iterable[DatedAmount], unit: CurrencyUnit) -> ConvertedTotal:
        amounts = list(amounts)
        self.load_rates(amounts, unit)
        total = Decimal(0)
        missing = _Missing()
        for item in amounts:
            converted = self._convert(item, unit)
            if converted is not None:
                total += converted.amount
            else:
                missing.add(item.amount)
        return ConvertedTotal(Money(total, unit), missing.totals())

    def convert_each(
        self, amounts: Iterable[MovementTotal], unit: CurrencyUnit
    ) -> Iterator[tuple[MovementTotal, Money | None]]:
        amounts = list(amounts)
        self.load_rates(amounts, unit)
        for item in amounts:
            yield item, self._convert(item, unit)

    def _convert(self, item: DatedAmount, unit: CurrencyUnit) -> Money | None:
        """Convert through CLP, the currency every rate refers to, or None without a rate."""
        amount = item.amount
        if amount.unit is unit:
            return amount
        rates = []
        for target in (CurrencyUnit.CLP, unit):
            if amount.unit is target:
                continue
            foreign = amount.unit if target is CurrencyUnit.CLP else target
            rate = self._recorded.get(item.exchange_rate_id)
            if rate is None or rate.rate_type is not foreign:
                rate = self._effective[foreign, item.occurred_on]
            if rate is None:
                return None
            amount = CurrencyConversionService.convert(amount, target, rate)
            rates.append(rate)
        self._used.update((rate.id, rate) for rate in rates)
        return amount


class _Missing:
    """Adds, per currency, what could not be converted."""

    def __init__(self) -> None:
        self._amounts: defaultdict[CurrencyUnit, Decimal] = defaultdict(Decimal)

    def add(self, money: Money) -> None:
        self._amounts[money.unit] += money.amount

    def totals(self) -> tuple[Money, ...]:
        return tuple(Money(amount, unit) for unit, amount in self._amounts.items())


@dataclass(frozen=True, slots=True)
class ConvertedMovements:
    """Movements already expressed in the report currency."""

    source: MovementTotal
    amount: Money


def convert_movements(
    converter: PeriodConverter, totals: Iterable[MovementTotal], currency: CurrencyUnit
) -> tuple[list[ConvertedMovements], tuple[Money, ...]]:
    """Return the converted movements and, per currency, what was left without a rate."""
    converted: list[ConvertedMovements] = []
    missing = _Missing()
    for total, amount in converter.convert_each(totals, currency):
        if amount is not None:
            converted.append(ConvertedMovements(total, amount))
        else:
            missing.add(total.amount)
    return converted, missing.totals()


def total_by_month(
    movements: Iterable[ConvertedMovements], first: Period, last: Period, currency: CurrencyUnit
) -> tuple[MonthTotalDTO, ...]:
    """Include months without movements, so the evolution has no gaps."""
    # Thousands of movements: adding plain numbers avoids checking the money each time.
    totals: defaultdict[tuple[int, int, MovementKind], Decimal] = defaultdict(Decimal)
    for movement in movements:
        day = movement.source.occurred_on
        totals[day.year, day.month, movement.source.kind] += movement.amount.amount
    result = []
    period = first
    while period <= last:
        income, expense = (
            Money(totals[period.year, period.month, kind], currency)
            for kind in (MovementKind.INCOME, MovementKind.EXPENSE)
        )
        result.append(MonthTotalDTO(period, income, expense, income - expense))
        period = period.shift(1)
    return tuple(result)


def calculate_budget_actuals(
    budgets: Iterable[Budget],
    totals: Iterable[MovementTotal],
    categories: Mapping[int, Category],
    converter: PeriodConverter,
) -> dict[int, ConvertedTotal]:
    """Return the spending of each budget; closed ones keep what they had when closed."""
    expenses = [total for total in totals if total.kind is MovementKind.EXPENSE]
    actuals: dict[int, ConvertedTotal] = {}
    for budget in budgets:
        if budget.closed_actual_amount is not None:
            actuals[budget.id] = ConvertedTotal(budget.closed_actual_amount)
            continue
        covered = (
            expense
            for expense in expenses
            if budget.covers(expense.category_id, categories[expense.category_id].kakeibo_group)
        )
        actuals[budget.id] = converter.total(covered, budget.planned_amount.unit)
    return actuals


def total_by_group(
    movements: Iterable[ConvertedMovements], categories: Mapping[int, Category], expense: Money
) -> tuple[GroupTotalDTO, ...]:
    totals = dict.fromkeys(KakeiboGroup, Decimal(0))
    for category_id, amount in _spent_by_category(movements).items():
        totals[categories[category_id].kakeibo_group] += amount
    return tuple(
        GroupTotalDTO(group, Money(amount, expense.unit), _share(amount, expense))
        for group, amount in totals.items()
    )


def total_by_category(
    movements: Iterable[ConvertedMovements], categories: Mapping[int, Category], expense: Money
) -> tuple[CategoryTotalDTO, ...]:
    totals = _spent_by_category(movements)
    ordered = sorted(totals.items(), key=lambda item: (-item[1], categories[item[0]].name))
    return tuple(
        CategoryTotalDTO(
            id=category_id,
            name=categories[category_id].name,
            kakeibo_group=categories[category_id].kakeibo_group,
            amount=Money(amount, expense.unit),
            percent=_share(amount, expense),
        )
        for category_id, amount in ordered
    )


def _spent_by_category(movements: Iterable[ConvertedMovements]) -> dict[int, Decimal]:
    totals: defaultdict[int, Decimal] = defaultdict(Decimal)
    for movement in movements:
        if movement.source.kind is MovementKind.EXPENSE:
            totals[movement.source.category_id] += movement.amount.amount
    return totals


def _share(amount: Decimal, total: Money) -> Decimal:
    return amount * 100 / total.amount if not total.is_zero else Decimal(0)
