from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from money_console.application import (
    AccountInput,
    AllocationInput,
    GoalInput,
    MovementInput,
    TransferInput,
)
from money_console.application.errors import NotFoundError, ValidationError
from money_console.application.ports import ReportFilter
from money_console.domain.enums import (
    AccountType,
    AllocationDirection,
    CurrencyUnit,
    KakeiboGroup,
    MovementKind,
)
from money_console.domain.money import Money
from money_console.domain.period import Period

FEBRUARY = Period(2026, 2)
QUARTER = ReportFilter(date(2026, 1, 1), date(2026, 3, 31))


def clp(amount: int | str) -> Money:
    return Money(Decimal(amount), CurrencyUnit.CLP)


def _account(services, name: str, currency=CurrencyUnit.CLP, initial=0) -> int:
    return services.accounts.create(
        AccountInput(name, AccountType.SAVINGS, currency, Decimal(initial), date(2026, 1, 1))
    ).id


def _register(services, account_id, kind, amount, day, category_id=None):
    return services.movements.create(
        MovementInput(account_id, kind, Decimal(amount), day, category_id=category_id)
    )


@pytest.fixture
def data(services) -> dict[str, int]:
    pesos, dollars = _account(services, "Pesos"), _account(services, "USD", CurrencyUnit.USD)
    coffee = services.categories.create("Café", KakeiboGroup.OPTIONAL).id
    rent = services.categories.create("Arriendo", KakeiboGroup.SURVIVAL).id
    services.rates.register_manual(CurrencyUnit.USD, Decimal(900), date(2026, 1, 1))
    services.rates.register_manual(CurrencyUnit.USD, Decimal(1000), date(2026, 3, 1))
    _register(services, pesos, MovementKind.INCOME, 100_000, date(2026, 1, 5))
    _register(services, pesos, MovementKind.EXPENSE, 30_000, date(2026, 1, 31), rent)
    _register(services, dollars, MovementKind.EXPENSE, 10, date(2026, 1, 10), coffee)
    _register(services, dollars, MovementKind.EXPENSE, 10, date(2026, 3, 31), coffee)
    _register(services, pesos, MovementKind.EXPENSE, 99_999, date(2026, 4, 1), rent)
    deleted = _register(services, pesos, MovementKind.EXPENSE, 7, date(2026, 1, 6), rent)
    services.movements.delete(deleted.id)
    return {"pesos": pesos, "dollars": dollars, "coffee": coffee, "rent": rent}


def test_report_converts_each_movement_with_the_rate_of_its_date(services, data) -> None:
    report = services.reports.generate(QUARTER)
    assert (report.income, report.expense, report.net) == (clp(100_000), clp(49_000), clp(51_000))
    assert [(str(m.period), m.income, m.expense) for m in report.months] == [
        ("2026-01", clp(100_000), clp(39_000)),
        ("2026-02", clp(0), clp(0)),
        ("2026-03", clp(0), clp(10_000)),
    ]
    assert [(c.name, c.amount) for c in report.categories] == [
        ("Arriendo", clp(30_000)),
        ("Café", clp(19_000)),
    ]
    assert sum(group.percent for group in report.groups) == 100
    assert [rate.value_clp for rate in report.rates] == [Decimal(900), Decimal(1000)]
    assert report.unconverted == ()


def test_filters_by_account_group_and_category(services, data) -> None:
    def expense(**filters) -> tuple[Money, Money]:
        report = services.reports.generate(
            ReportFilter(QUARTER.start_date, QUARTER.end_date, **filters)
        )
        return report.income, report.expense

    assert expense(account_id=data["pesos"]) == (clp(100_000), clp(30_000))
    # Income has no category, so these reports only contain expenses.
    assert expense(kakeibo_group=KakeiboGroup.OPTIONAL) == (clp(0), clp(19_000))
    assert expense(category_id=data["rent"]) == (clp(0), clp(30_000))
    assert expense(category_id=data["rent"], account_id=data["dollars"]) == (clp(0), clp(0))
    assert expense(category_id=data["rent"], kakeibo_group=KakeiboGroup.OPTIONAL)[1] == clp(0)

    report = services.reports.generate(
        ReportFilter(*_dates(QUARTER), account_id=data["pesos"], category_id=data["rent"])
    )
    assert (report.account_name, report.category_name) == ("Pesos", "Arriendo")
    assert report.rates == ()


def _dates(criteria: ReportFilter) -> tuple[date, date]:
    return criteria.start_date, criteria.end_date


def test_transfers_do_not_count_but_their_fee_does(services, data) -> None:
    other = _account(services, "Otra")
    services.transfers.create(
        TransferInput(
            data["pesos"],
            other,
            Decimal(5_000),
            FEBRUARY.start,
            fee_amount=Decimal(300),
            fee_category_id=data["rent"],
        )
    )
    report = services.reports.generate(ReportFilter(FEBRUARY.start, FEBRUARY.end))
    assert (report.income, report.expense) == (clp(0), clp(300))


def test_amounts_without_a_rate_are_reported_apart(services) -> None:
    funds = _account(services, "Fondo", CurrencyUnit.UF)
    _register(services, funds, MovementKind.INCOME, 1, FEBRUARY.start)
    _register(services, funds, MovementKind.INCOME, 2, FEBRUARY.end)
    report = services.reports.generate(QUARTER)
    assert report.income == clp(0)
    assert report.unconverted == (Money(Decimal(3), CurrencyUnit.UF),)


def test_goals_show_what_was_saved_at_the_end_of_the_report(services, data) -> None:
    goal = services.goals.create(GoalInput("Viaje", Decimal(10_000), CurrencyUnit.CLP))
    for day in (FEBRUARY.start, date(2026, 5, 1)):
        services.goals.allocate(
            goal.id, AllocationInput(AllocationDirection.CONTRIBUTION, Decimal(2_500), day)
        )
    (saved,) = services.reports.generate(QUARTER).goals
    assert (saved.saved, saved.percent) == (clp(2_500), 25)
    by_group = ReportFilter(*_dates(QUARTER), kakeibo_group=KakeiboGroup.EXTRA)
    assert services.reports.generate(by_group).goals == ()


def test_invalid_reports(services) -> None:
    start, end = _dates(QUARTER)
    for criteria in (ReportFilter(end, start), ReportFilter(date(2010, 1, 1), end)):
        with pytest.raises(ValidationError):
            services.reports.generate(criteria)
    for filters in ({"account_id": 99}, {"category_id": 99}):
        with pytest.raises(NotFoundError):
            services.reports.generate(ReportFilter(start, end, **filters))


def test_overview_values_balances_with_the_latest_rate(services, data) -> None:
    current = Period.current()
    debt = _account(services, "Deuda", initial=-4_000)
    empty = _account(services, "Vacía")
    services.accounts.deactivate(empty)
    services.accounts.deactivate(debt)
    _register(services, data["dollars"], MovementKind.INCOME, 50, current.start)

    overview = services.dashboard.get().overview
    # An inactive account only disappears when it no longer holds money.
    assert {account.name for account in overview.accounts} == {"Pesos", "USD", "Deuda"}
    assert overview.debts == clp(-4_000) + clp(100_000 - 30_000 - 99_999)
    assert overview.assets == clp(30_000)
    assert overview.total == overview.assets + overview.debts
    assert len(overview.months) == 6
    assert (overview.months[-1].period, overview.months[-1].income) == (current, clp(50_000))
    assert overview.missing_rates == frozenset()

    _account(services, "Fondo", CurrencyUnit.UF, initial=3)
    assert services.dashboard.get().overview.missing_rates == {CurrencyUnit.UF}
