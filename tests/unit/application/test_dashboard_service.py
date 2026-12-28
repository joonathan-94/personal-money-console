from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from money_console.application import AccountInput, MovementInput
from money_console.application import dashboard_service as dashboard
from money_console.domain.enums import AccountType, CurrencyUnit, KakeiboGroup, MovementKind
from money_console.domain.money import Money


def clp(amount: int) -> Money:
    return Money(Decimal(amount), CurrencyUnit.CLP)


def _today(monkeypatch: pytest.MonkeyPatch, day: date) -> None:
    monkeypatch.setattr(dashboard, "business_today", lambda: day)


@pytest.fixture
def register(services):
    account = services.accounts.create(
        AccountInput("Pesos", AccountType.CHECKING, CurrencyUnit.CLP, Decimal(0), date(2026, 1, 1))
    ).id

    def add(kind, amount, day, category_id=None) -> None:
        services.movements.create(
            MovementInput(account, kind, Decimal(amount), day, category_id=category_id)
        )

    return add


def test_month_is_compared_with_the_same_days_of_the_previous_one(
    services, register, monkeypatch
) -> None:
    food = services.categories.create("Comida", KakeiboGroup.SURVIVAL).id
    coffee = services.categories.create("Café", KakeiboGroup.OPTIONAL).id
    register(MovementKind.INCOME, 2_000, date(2026, 2, 5))
    register(MovementKind.EXPENSE, 1_000, date(2026, 2, 15), food)
    register(MovementKind.EXPENSE, 5_000, date(2026, 2, 16), food)  # Later than today's day.
    register(MovementKind.INCOME, 10_000, date(2026, 3, 1))
    register(MovementKind.EXPENSE, 3_000, date(2026, 3, 10), food)
    register(MovementKind.EXPENSE, 1_500, date(2026, 3, 15), coffee)
    _today(monkeypatch, date(2026, 3, 15))

    insights = services.dashboard.get().insights

    assert (insights.previous_income, insights.previous_expense) == (clp(2_000), clp(1_000))
    assert insights.daily_expense == clp(300)
    assert insights.savings_rate == Decimal(55)
    spent = {group.kakeibo_group: group.amount for group in insights.groups}
    assert spent[KakeiboGroup.SURVIVAL] == clp(3_000)
    assert spent[KakeiboGroup.OPTIONAL] == clp(1_500)
    assert [category.name for category in insights.categories] == ["Comida", "Café"]


def test_shorter_previous_month_counts_whole(services, register, monkeypatch) -> None:
    food = services.categories.create("Comida", KakeiboGroup.SURVIVAL).id
    register(MovementKind.EXPENSE, 700, date(2026, 2, 28), food)
    _today(monkeypatch, date(2026, 3, 31))

    insights = services.dashboard.get().insights

    assert insights.previous_expense == clp(700)
    assert insights.savings_rate is None  # There is no income to compare with.
    assert insights.daily_expense == clp(0)
    assert insights.categories == ()
