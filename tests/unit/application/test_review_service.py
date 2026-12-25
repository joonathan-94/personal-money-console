from __future__ import annotations

from dataclasses import replace
from datetime import date
from decimal import Decimal

import pytest

from money_console.application import (
    AccountInput,
    AllocationInput,
    BudgetInput,
    GoalInput,
    MovementInput,
    ReviewInput,
    TransferInput,
)
from money_console.application.errors import NotFoundError, ValidationError
from money_console.domain.enums import (
    AccountType,
    AllocationDirection,
    CurrencyUnit,
    KakeiboGroup,
    MovementKind,
)
from money_console.domain.kakeibo_review import KakeiboReviewValidationError
from money_console.domain.period import Period

PERIOD = Period(2026, 2)
ANSWERS = ReviewInput(date(2026, 3, 1), summary=" Buen mes ", what_worked="Cocinar en casa")


def test_a_month_has_a_single_editable_review(services, uow) -> None:
    created = services.reviews.save(PERIOD, ANSWERS)
    assert created.summary == "Buen mes"
    edited = services.reviews.save(PERIOD, replace(ANSWERS, summary="", what_to_improve="Taxis"))
    assert edited.id == created.id
    assert (edited.summary, edited.what_worked, edited.what_to_improve) == (
        "",
        "Cocinar en casa",
        "Taxis",
    )
    older = services.reviews.save(PERIOD.shift(-1), ANSWERS)
    assert services.reviews.list_all() == (edited, older)
    assert services.reviews.get_period(PERIOD).review == edited

    services.reviews.delete(PERIOD)
    assert services.reviews.list_all() == (older,)
    assert services.reviews.get_period(PERIOD).review is None
    with pytest.raises(NotFoundError):
        services.reviews.delete(PERIOD)


def test_invalid_reviews(services) -> None:
    for data in (
        ReviewInput(date(2026, 3, 1), summary=" \n"),
        replace(ANSWERS, reviewed_on=date(2026, 1, 31)),
    ):
        with pytest.raises(KakeiboReviewValidationError):
            services.reviews.save(PERIOD, data)
    with pytest.raises(ValidationError):
        services.reviews.save(Period.current().shift(1), ANSWERS)
    assert services.reviews.save(
        Period.current(), replace(ANSWERS, reviewed_on=Period.current().start)
    )


def test_review_stays_editable_after_closing_the_budgets(services) -> None:
    services.budgets.create(BudgetInput(PERIOD, Decimal(1), kakeibo_group=KakeiboGroup.EXTRA))
    services.budgets.close_period(PERIOD)
    services.reviews.save(PERIOD, ANSWERS)
    assert services.reviews.save(PERIOD, replace(ANSWERS, summary="Otro")).summary == "Otro"


def test_summary_compares_with_the_previous_month(services) -> None:
    def account(name: str, currency: CurrencyUnit) -> int:
        return services.accounts.create(
            AccountInput(name, AccountType.SAVINGS, currency, Decimal(500), date(2026, 1, 1))
        ).id

    pesos, dollars = account("Pesos", CurrencyUnit.CLP), account("USD", CurrencyUnit.USD)
    other = account("Otra", CurrencyUnit.CLP)
    coffee = services.categories.create("Café", KakeiboGroup.OPTIONAL).id
    rent = services.categories.create("Arriendo", KakeiboGroup.SURVIVAL).id

    def register(kind, amount, day, account_id=pesos, category_id=None) -> None:
        services.movements.create(
            MovementInput(account_id, kind, Decimal(amount), day, category_id=category_id)
        )

    register(MovementKind.INCOME, 5000, PERIOD.start)
    register(MovementKind.EXPENSE, 1000, PERIOD.end, category_id=rent)
    register(MovementKind.EXPENSE, 300, PERIOD.end, category_id=coffee)
    register(MovementKind.EXPENSE, 2, PERIOD.end, dollars, coffee)
    register(MovementKind.INCOME, 4000, PERIOD.shift(-1).end)
    services.transfers.create(TransferInput(pesos, other, Decimal(900), PERIOD.start))
    services.budgets.create(BudgetInput(PERIOD, Decimal(200), category_id=coffee))
    services.budgets.create(BudgetInput(PERIOD, Decimal(9000), category_id=rent))
    goal = services.goals.create(GoalInput("Viaje", Decimal(1000), CurrencyUnit.CLP))
    for direction, amount, day in (
        (AllocationDirection.CONTRIBUTION, 400, PERIOD.shift(-1).end),
        (AllocationDirection.CONTRIBUTION, 100, PERIOD.start),
        (AllocationDirection.WITHDRAWAL, 150, PERIOD.end),
    ):
        services.goals.allocate(goal.id, AllocationInput(direction, Decimal(amount), day))

    view = services.reviews.get_period(PERIOD)
    assert view.current.missing_rates == {CurrencyUnit.USD}
    services.rates.register_manual(CurrencyUnit.USD, Decimal(900), PERIOD.start)
    view = services.reviews.get_period(PERIOD)
    now, before = view.current, view.previous
    assert (now.income.amount, now.expense.amount, now.net.amount) == (5000, 3100, 1900)
    assert {group.value: money.amount for group, money in now.expense_by_group.items()} == {
        "SURVIVAL": 1000,
        "OPTIONAL": 2100,
        "CULTURE": 0,
        "EXTRA": 0,
    }
    assert (now.goal_savings.amount, now.exceeded_budgets, now.budget_count) == (-50, 1, 2)
    assert now.missing_rates == frozenset()
    assert (before.period, before.income.amount, before.net.amount) == (
        PERIOD.shift(-1),
        4000,
        4000,
    )
    assert (before.goal_savings.amount, before.budget_count) == (400, 0)
    in_dollars = services.reviews.get_period(PERIOD, CurrencyUnit.USD).current
    assert in_dollars.income.amount == Decimal("5.56")
