from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from money_console.application import (
    AccountInput,
    ConfirmInput,
    MovementInput,
    PlanInput,
    RecurringInput,
    checks,
    dashboard_service,
    plan_service,
    recurring_service,
)
from money_console.application.errors import NotFoundError, ValidationError
from money_console.domain.enums import (
    AccountType,
    CurrencyUnit,
    Frequency,
    KakeiboGroup,
    MovementKind,
    RecurringKind,
)
from money_console.domain.monthly_plan import MonthlyPlanValidationError
from money_console.domain.period import Period

TODAY = date(2026, 12, 16)  # A Wednesday, with 16 days left counting it.
DECEMBER = Period(2026, 12)
PLAN = PlanInput(Decimal(1_180_000), Decimal(90_000))
EXPENSE, INCOME, TRANSFER = RecurringKind.EXPENSE, RecurringKind.INCOME, RecurringKind.TRANSFER


@pytest.fixture(autouse=True)
def set_today(monkeypatch):
    def change(day: date) -> None:
        for module in (plan_service, recurring_service, dashboard_service, checks):
            monkeypatch.setattr(module, "business_today", lambda: day)

    change(TODAY)
    return change


@pytest.fixture
def accounts(services) -> dict[str, int]:
    return {
        name: services.accounts.create(
            AccountInput(name, account_type, currency, Decimal(balance), date(2026, 1, 1))
        ).id
        for name, account_type, currency, balance in (
            ("Banco", AccountType.CHECKING, CurrencyUnit.CLP, 3_000_000),
            ("Ahorro", AccountType.SAVINGS, CurrencyUnit.CLP, 0),
            ("Dólares", AccountType.SAVINGS, CurrencyUnit.USD, 0),
        )
    }


@pytest.fixture
def categories(services) -> dict[KakeiboGroup, int]:
    return {group: services.categories.create(group.value, group).id for group in KakeiboGroup}


@pytest.fixture
def spend(services, accounts, categories):
    def register(day, amount, group=KakeiboGroup.OPTIONAL, account="Banco") -> int:
        return services.movements.create(
            MovementInput(
                accounts[account],
                MovementKind.EXPENSE,
                Decimal(amount),
                day,
                category_id=categories[group],
            )
        ).id

    return register


@pytest.fixture
def repeat(services, accounts, categories):
    def create(name, kind, amount, next_on, frequency=Frequency.MONTHLY, to=None) -> int:
        return services.recurring.create(
            RecurringInput(
                name,
                kind,
                Decimal(amount),
                accounts["Banco"],
                frequency,
                next_on,
                to_account_id=accounts[to] if to else None,
                category_id=categories[KakeiboGroup.SURVIVAL] if kind is EXPENSE else None,
            )
        )

    return create


def test_the_plan_of_a_month(services, spend, repeat) -> None:
    rent = repeat("Arriendo", EXPENSE, 385_000, date(2026, 12, 5))
    services.recurring.confirm(
        rent, date(2026, 12, 5), ConfirmInput(Decimal(390_000), date(2026, 12, 7))
    )
    repeat("Internet", EXPENSE, 22_000, date(2026, 12, 20))
    repeat("Gimnasio", EXPENSE, 10_000, date(2026, 11, 30))  # One is late, the other to come.
    repeat("Seguro", EXPENSE, 70_000, date(2027, 1, 1))
    repeat("Ahorro", TRANSFER, 90_000, date(2026, 12, 20), to="Ahorro")
    spend(date(2026, 11, 30), 999)
    spend(date(2026, 12, 10), 100_000)
    spend(TODAY, 20_000)
    services.plans.save(DECEMBER, PLAN)

    page = services.plans.get_period(DECEMBER)
    plan = page.plan
    assert (plan.fixed.amount, page.fixed_total.amount) == (432_000, 432_000)
    # 1.180.000 - 90.000 - 432.000, and then - 120.000.
    assert (plan.available.amount, plan.spent.amount, plan.remaining.amount) == (
        658_000,
        120_000,
        538_000,
    )
    assert (plan.guide.today.amount, plan.guide.week.amount) == (14_875, 154_375)
    assert page.projection.expense.amount == 664_500
    assert [(f.name, f.day.day, f.is_paid, f.amount.amount) for f in page.fixed] == [
        ("Gimnasio", 30, False, 10_000),
        ("Internet", 20, False, 22_000),
        ("Gimnasio", 30, False, 10_000),
        ("Arriendo", 7, True, 390_000),
    ]
    assert services.dashboard.get().plan == plan


def test_a_fixed_expense_paid_today_does_not_use_up_the_day(services, spend, repeat) -> None:
    internet = repeat("Internet", EXPENSE, 22_000, TODAY)
    services.plans.save(DECEMBER, PLAN)
    before = services.plans.get_period(DECEMBER).plan
    services.recurring.confirm(internet, TODAY, ConfirmInput(Decimal(22_000), TODAY))
    assert services.plans.get_period(DECEMBER).plan == before

    movement = services.movements.search().items[0].id
    services.movements.delete(movement)
    assert services.plans.get_period(DECEMBER).plan.fixed.is_zero
    services.movements.restore(movement)
    services.recurring.delete(internet)
    after = services.plans.get_period(DECEMBER).plan
    # Without its recurring item it is one more expense, and what is left stays the same.
    assert (after.fixed.amount, after.spent.amount) == (0, 22_000)
    assert after.remaining == before.remaining


def test_expenses_with_a_later_date_are_already_discounted(services, spend) -> None:
    spend(TODAY, 1_600)
    spend(date(2026, 12, 25), 50_000)
    services.plans.save(DECEMBER, PLAN)
    page = services.plans.get_period(DECEMBER)
    assert (page.plan.spent.amount, page.plan.remaining.amount) == (51_600, 1_038_400)
    assert page.plan.guide.today.amount == 1_040_000 // 16 - 1_600
    assert page.projection.expense.amount == 1_600 * 31 // 16 + 50_000


def test_other_months(services, spend, repeat) -> None:
    repeat("Gimnasio", EXPENSE, 10_000, date(2026, 11, 30))
    spend(date(2026, 11, 15), 5_000)
    for period in (DECEMBER.shift(-1), DECEMBER.shift(1), DECEMBER.shift(-12)):
        services.plans.save(period, PLAN)
    past = services.plans.get_period(DECEMBER.shift(-1))
    assert (past.plan.fixed.amount, past.plan.spent.amount) == (0, 5_000)
    assert past.plan.guide is past.projection is None
    following = services.plans.get_period(DECEMBER.shift(1))
    # Only its own date: what is late belongs to the current month.
    assert [f.day for f in following.fixed] == [date(2027, 1, 30)]
    assert following.plan.guide is following.projection is None
    spend(date(2025, 12, 3), 7_000)
    assert services.plans.get_period(DECEMBER.shift(-12)).plan.spent.amount == 7_000


def test_a_month_has_a_single_editable_plan(services, uow) -> None:
    services.plans.save(DECEMBER, PLAN)
    services.plans.save(DECEMBER, PlanInput(Decimal(500), Decimal("0.5"), CurrencyUnit.USD))
    page = services.plans.get_period(DECEMBER)
    assert (page.currency, str(page.plan.savings_target)) == (CurrencyUnit.USD, "USD 0,50")
    assert (len(uow.plans.rows), page.suggestion) == (1, None)
    services.plans.delete(DECEMBER)
    assert services.plans.get_period(DECEMBER).plan is None
    with pytest.raises(NotFoundError):
        services.plans.delete(DECEMBER)
    with pytest.raises(MonthlyPlanValidationError):
        services.plans.save(DECEMBER, PlanInput(Decimal(0), Decimal(0)))
    with pytest.raises(ValidationError):
        services.plans.save(Period(2206, 12), PLAN)


def test_suggestions_come_from_what_repeats_or_from_the_last_plan(services, repeat) -> None:
    assert services.plans.get_period(DECEMBER).suggestion.expected_income is None
    services.plans.save(DECEMBER.shift(-3), PLAN)
    suggestion = services.plans.get_period(DECEMBER).suggestion
    assert (suggestion.expected_income.amount, suggestion.savings_target.amount) == (
        1_180_000,
        90_000,
    )
    salary = repeat("Sueldo", INCOME, 700_000, date(2026, 11, 30))
    repeat("Clases", INCOME, 10_000, date(2026, 12, 3), Frequency.WEEKLY)  # Five Thursdays.
    repeat("Al banco", TRANSFER, 50_000, date(2026, 12, 1), to="Ahorro")
    suggestion = services.plans.get_period(DECEMBER).suggestion
    assert (suggestion.expected_income.amount, suggestion.savings_target.amount) == (
        750_000,
        50_000,
    )
    services.recurring.pause(salary)
    assert services.plans.get_period(DECEMBER).suggestion.expected_income.amount == 50_000


def test_the_cushion_uses_complete_months(services, spend, set_today) -> None:
    survival = KakeiboGroup.SURVIVAL
    empty = services.plans.get_period(DECEMBER).cushion
    assert (empty.months, empty.essential_months, empty.total_months) == (0, None, None)
    spend(date(2026, 12, 3), 90_000)
    assert services.plans.get_period(DECEMBER).cushion.months == 0

    spend(date(2026, 10, 7), 300_000, survival)
    spend(date(2026, 10, 9), 100_000)
    spend(date(2026, 11, 30), 500_000, survival)
    cushion = services.plans.get_period(DECEMBER).cushion
    assert (cushion.months, cushion.funds.amount) == (2, 2_010_000)
    assert (cushion.monthly_essential.amount, cushion.monthly_expense.amount) == (400_000, 450_000)
    assert cushion.essential_months == Decimal("5.025")
    assert round(cushion.total_months, 3) == Decimal("4.467")
    # Another month shows the same cushion: it is about today.
    assert services.plans.get_period(DECEMBER.shift(-9)).cushion == cushion

    spend(date(2026, 9, 8), 1_000)  # A month registered from the 8th on does not count.
    assert services.plans.get_period(DECEMBER).cushion.months == 2
    spend(date(2026, 6, 1), 1_000)
    spend(date(2026, 5, 31), 1_000)
    assert services.plans.get_period(DECEMBER).cushion.months == 6


def test_a_missing_rate_is_reported(services, spend) -> None:
    services.plans.save(DECEMBER, PLAN)
    spend(TODAY, 10, account="Dólares")
    page = services.plans.get_period(DECEMBER)
    assert page.missing_rates == page.plan.missing_rates == {CurrencyUnit.USD}
    services.rates.register_manual(CurrencyUnit.USD, Decimal(900), TODAY)
    page = services.plans.get_period(DECEMBER)
    assert (page.missing_rates, page.plan.spent.amount) == (frozenset(), 9_000)


def test_home_only_asks_for_a_plan_to_who_uses_them(services) -> None:
    home = services.dashboard.get()
    assert (home.plan, home.lacks_plan) == (None, False)
    services.plans.save(DECEMBER.shift(-1), PLAN)
    assert services.dashboard.get().lacks_plan
    services.plans.save(DECEMBER, PLAN)
    home = services.dashboard.get(CurrencyUnit.USD)
    assert (home.plan.remaining.unit, home.lacks_plan) == (CurrencyUnit.CLP, False)
    services.plans.delete(DECEMBER)
    services.plans.delete(DECEMBER.shift(-1))
    assert not services.dashboard.get().lacks_plan


def test_the_review_remembers_the_plan(services) -> None:
    assert services.reviews.get_period(DECEMBER).planned_savings is None
    services.plans.save(DECEMBER, PLAN)
    assert services.reviews.get_period(DECEMBER).planned_savings.amount == 90_000
    assert services.reviews.get_period(DECEMBER.shift(-1)).planned_savings is None
