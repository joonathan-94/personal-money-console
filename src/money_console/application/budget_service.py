from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, replace
from datetime import date
from decimal import Decimal

from money_console.application.checks import require_category
from money_console.application.dto import BudgetDTO, BudgetPeriodDTO
from money_console.application.errors import ConflictError, NotFoundError, ValidationError
from money_console.application.ports import ExpenseTotal, UnitOfWork, UnitOfWorkFactory
from money_console.domain.budget import (
    DEFAULT_ALERT_THRESHOLD,
    Budget,
    BudgetProgressCalculator,
)
from money_console.domain.category import Category
from money_console.domain.conversion_service import CurrencyConversionService
from money_console.domain.enums import AuditAction, CurrencyUnit, KakeiboGroup
from money_console.domain.exchange_rate import ExchangeRate
from money_console.domain.money import Money
from money_console.domain.period import Period


@dataclass(frozen=True, slots=True)
class BudgetInput:
    """A new budget: set either `kakeibo_group` or `category_id`."""

    period: Period
    amount: Decimal
    currency: CurrencyUnit = CurrencyUnit.CLP
    kakeibo_group: KakeiboGroup | None = None
    category_id: int | None = None


@dataclass(frozen=True, slots=True)
class _Actual:
    total: Money
    unconverted: tuple[Money, ...]


class BudgetService:
    def __init__(self, uow_factory: UnitOfWorkFactory) -> None:
        self._uow_factory = uow_factory

    def create(self, data: BudgetInput) -> None:
        budget = Budget(
            period=data.period,
            planned_amount=Money(data.amount, data.currency),
            kakeibo_group=data.kakeibo_group,
            category_id=data.category_id,
        )
        with self._uow_factory() as uow:
            if data.category_id is not None:
                require_category(uow, data.category_id)
            existing = uow.budgets.list_by_period(data.period)
            if any(other.is_closed for other in existing):
                raise ConflictError("El mes está cerrado. Reábrelo para agregar presupuestos.")
            if any(
                (other.kakeibo_group, other.category_id)
                == (budget.kakeibo_group, budget.category_id)
                for other in existing
            ):
                raise ConflictError("Ya hay un presupuesto para ese grupo o categoría en el mes.")
            uow.budgets.save(budget)
            uow.commit()

    def update(self, budget_id: int, amount: Decimal, currency: CurrencyUnit) -> None:
        with self._uow_factory() as uow:
            budget = self._get_open(uow, budget_id)
            uow.budgets.save(replace(budget, planned_amount=Money(amount, currency)))
            uow.commit()

    def delete(self, budget_id: int) -> None:
        with self._uow_factory() as uow:
            uow.budgets.delete(self._get_open(uow, budget_id))
            uow.commit()

    def get_period(
        self, period: Period, *, alert_threshold: int = DEFAULT_ALERT_THRESHOLD
    ) -> BudgetPeriodDTO:
        with self._uow_factory() as uow:
            budgets = uow.budgets.list_by_period(period)
            categories = {category.id: category for category in uow.categories.list_all()}
            actuals = self._calculate_actuals(uow, budgets, categories)
        items = [
            self._to_dto(budget, actuals[budget.id], categories, alert_threshold)
            for budget in budgets
        ]
        items.sort(key=lambda item: (item.category_name is not None, item.category_name or ""))
        return BudgetPeriodDTO(
            period=period,
            budgets=tuple(items),
            is_closed=any(budget.is_closed for budget in budgets),
            has_ended=period < Period.current(),
        )

    def close_period(self, period: Period) -> None:
        """Freeze the budgets of a finished month together with their actual spending."""
        if period >= Period.current():
            raise ValidationError("Solo puedes cerrar un mes que ya terminó.")
        with self._uow_factory() as uow:
            budgets = [b for b in uow.budgets.list_by_period(period) if not b.is_closed]
            if not budgets:
                raise ConflictError("No hay presupuestos abiertos en ese mes.")
            categories = {category.id: category for category in uow.categories.list_all()}
            actuals = self._calculate_actuals(uow, budgets, categories)
            missing = sorted({m.unit for actual in actuals.values() for m in actual.unconverted})
            if missing:
                raise ValidationError(
                    f"Hay gastos sin convertir por falta de tasa ({', '.join(missing)}). "
                    "Regístrala en la sección Tasas antes de cerrar el mes."
                )
            for budget in budgets:
                budget.close(actuals[budget.id].total)
                uow.budgets.save(budget)
            uow.commit()

    def reopen_period(self, period: Period) -> None:
        """Discard the frozen spending, which is calculated again from the movements."""
        with self._uow_factory() as uow:
            budgets = [b for b in uow.budgets.list_by_period(period) if b.is_closed]
            if not budgets:
                raise ConflictError("El mes no está cerrado.")
            for budget in budgets:
                budget.reopen()
                uow.budgets.save(budget, audit_action=AuditAction.RESTORE)
            uow.commit()

    @staticmethod
    def _get_open(uow: UnitOfWork, budget_id: int) -> Budget:
        budget = uow.budgets.get_by_id(budget_id)
        if budget is None:
            raise NotFoundError(f"El presupuesto {budget_id} no existe.")
        if budget.is_closed:
            raise ConflictError("El mes está cerrado. Reábrelo para cambiar sus presupuestos.")
        return budget

    @staticmethod
    def _calculate_actuals(
        uow: UnitOfWork, budgets: Iterable[Budget], categories: Mapping[int, Category]
    ) -> dict[int, _Actual]:
        actuals: dict[int, _Actual] = {}
        converter = _ExpenseConverter(uow)
        expenses: Iterable[ExpenseTotal] | None = None
        for budget in budgets:
            if budget.closed_actual_amount is not None:
                actuals[budget.id] = _Actual(budget.closed_actual_amount, ())
                continue
            if expenses is None:
                expenses = uow.movements.expense_totals(budget.period.start, budget.period.end)
            actuals[budget.id] = converter.total(
                (
                    expense
                    for expense in expenses
                    if budget.covers(
                        expense.category_id, categories[expense.category_id].kakeibo_group
                    )
                ),
                budget.planned_amount.unit,
            )
        return actuals

    @staticmethod
    def _to_dto(
        budget: Budget,
        actual: _Actual,
        categories: Mapping[int, Category],
        alert_threshold: int,
    ) -> BudgetDTO:
        progress = BudgetProgressCalculator.calculate(
            budget.planned_amount, actual.total, alert_threshold
        )
        return BudgetDTO(
            id=budget.id,
            period=budget.period,
            kakeibo_group=budget.kakeibo_group,
            category_id=budget.category_id,
            category_name=(
                categories[budget.category_id].name if budget.category_id is not None else None
            ),
            planned=budget.planned_amount,
            actual=progress.actual,
            remaining=progress.remaining,
            percent=progress.percent,
            alert=progress.alert,
            unconverted=actual.unconverted,
            is_closed=budget.is_closed,
        )


class _ExpenseConverter:
    """Adds expenses in one currency, using the rate in force on the date of each one."""

    def __init__(self, uow: UnitOfWork) -> None:
        self._uow = uow
        self._effective: dict[tuple[CurrencyUnit, date], ExchangeRate | None] = {}

    def total(self, expenses: Iterable[ExpenseTotal], unit: CurrencyUnit) -> _Actual:
        total = Money(Decimal(0), unit)
        missing: dict[CurrencyUnit, Money] = {}
        for expense in expenses:
            converted = self._convert(expense, unit)
            if converted is not None:
                total += converted
            else:
                pending = missing.get(expense.amount.unit)
                missing[expense.amount.unit] = (
                    pending + expense.amount if pending else expense.amount
                )
        return _Actual(total, tuple(missing.values()))

    def _convert(self, expense: ExpenseTotal, unit: CurrencyUnit) -> Money | None:
        """Convert through CLP, the currency every rate refers to."""
        amount = expense.amount
        if amount.unit is unit:
            return amount
        for target in (CurrencyUnit.CLP, unit):
            if amount.unit is target:
                continue
            foreign = amount.unit if target is CurrencyUnit.CLP else target
            rate = self._find_rate(expense, foreign)
            if rate is None:
                return None
            amount = CurrencyConversionService.convert(amount, target, rate)
        return amount

    def _find_rate(self, expense: ExpenseTotal, unit: CurrencyUnit) -> ExchangeRate | None:
        if expense.exchange_rate_id is not None:
            recorded = self._uow.rates.get_by_id(expense.exchange_rate_id)
            if recorded is not None and recorded.rate_type is unit:
                return recorded
        key = (unit, expense.occurred_on)
        if key not in self._effective:
            self._effective[key] = self._uow.rates.get_effective_rate(*key)
        return self._effective[key]
