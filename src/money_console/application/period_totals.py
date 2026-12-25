"""Monthly figures shared by budgets and reviews."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from money_console.application.ports import DatedAmount, MovementTotal, UnitOfWork
from money_console.domain.budget import Budget
from money_console.domain.category import Category
from money_console.domain.conversion_service import CurrencyConversionService
from money_console.domain.enums import CurrencyUnit, MovementKind
from money_console.domain.exchange_rate import ExchangeRate
from money_console.domain.money import Money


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
        self._used: dict[int, ExchangeRate] = {}

    @property
    def rates_used(self) -> tuple[ExchangeRate, ...]:
        return tuple(self._used.values())

    def total(self, amounts: Iterable[DatedAmount], unit: CurrencyUnit) -> ConvertedTotal:
        total = Money(Decimal(0), unit)
        missing: dict[CurrencyUnit, Money] = {}
        for item in amounts:
            converted = self.convert(item, unit)
            if converted is not None:
                total += converted
            else:
                pending = missing.get(item.amount.unit)
                missing[item.amount.unit] = pending + item.amount if pending else item.amount
        return ConvertedTotal(total, tuple(missing.values()))

    def convert(self, item: DatedAmount, unit: CurrencyUnit) -> Money | None:
        """Convert through CLP, the currency every rate refers to, or None without a rate."""
        amount = item.amount
        if amount.unit is unit:
            return amount
        rates = []
        for target in (CurrencyUnit.CLP, unit):
            if amount.unit is target:
                continue
            foreign = amount.unit if target is CurrencyUnit.CLP else target
            rate = self._find_rate(item, foreign)
            if rate is None:
                return None
            amount = CurrencyConversionService.convert(amount, target, rate)
            rates.append(rate)
        self._used |= {rate.id: rate for rate in rates}
        return amount

    def _find_rate(self, item: DatedAmount, unit: CurrencyUnit) -> ExchangeRate | None:
        if item.exchange_rate_id is not None:
            recorded = self._uow.rates.get_by_id(item.exchange_rate_id)
            if recorded is not None and recorded.rate_type is unit:
                return recorded
        key = (unit, item.occurred_on)
        if key not in self._effective:
            self._effective[key] = self._uow.rates.get_effective_rate(*key)
        return self._effective[key]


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
