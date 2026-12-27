from __future__ import annotations

from collections.abc import Iterable, Mapping
from decimal import Decimal

from money_console.application.budget_service import build_budget_period
from money_console.application.dto import AccountDTO, DashboardDTO, OverviewDTO
from money_console.application.goal_service import build_goals
from money_console.application.period_totals import (
    PeriodConverter,
    convert_movements,
    total_by_month,
)
from money_console.application.ports import DatedAmount, UnitOfWork, UnitOfWorkFactory
from money_console.domain.account import Account
from money_console.domain.budget import DEFAULT_ALERT_THRESHOLD
from money_console.domain.enums import CurrencyUnit
from money_console.domain.period import Period, business_today

OVERVIEW_MONTHS = 6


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
        with self._uow_factory() as uow:
            accounts = uow.accounts.list_all()
            net_totals = uow.movements.net_totals_by_account()
            goals = build_goals(uow, accounts, net_totals)
            return DashboardDTO(
                overview=_build_overview(uow, accounts, net_totals, currency),
                budgets=build_budget_period(uow, Period.current(), alert_threshold).budgets,
                goals=tuple(goal for goal in goals if goal.is_open),
            )


def _build_overview(
    uow: UnitOfWork,
    accounts: Iterable[Account],
    net_totals: Mapping[int, Decimal],
    currency: CurrencyUnit,
) -> OverviewDTO:
    """Return balances valued with the latest rates and the evolution of recent months."""
    today = business_today()
    current = Period(today.year, today.month)
    first = current.shift(1 - OVERVIEW_MONTHS)
    converter = PeriodConverter(uow)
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
    movements, missing = convert_movements(
        converter, uow.movements.period_totals(first.start, current.end), currency
    )
    return OverviewDTO(
        accounts=tuple(items),
        total=assets.total + debts.total,
        assets=assets.total,
        debts=debts.total,
        months=total_by_month(movements, first, current, currency),
        missing_rates=frozenset(
            money.unit for money in (*assets.unconverted, *debts.unconverted, *missing)
        ),
    )
