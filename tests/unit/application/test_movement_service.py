from __future__ import annotations

from dataclasses import replace
from datetime import date
from decimal import Decimal

import pytest

from money_console.application import AccountInput, MovementInput
from money_console.application.errors import ConflictError, NotFoundError, ValidationError
from money_console.domain.enums import (
    AccountType,
    CurrencyUnit,
    KakeiboGroup,
    MovementDirection,
    MovementKind,
)
from money_console.domain.money import Money, MoneyError
from money_console.domain.movement import Movement, MovementValidationError


def _account(services, account_type=AccountType.CHECKING, currency=CurrencyUnit.CLP):
    return services.accounts.create(
        AccountInput(
            name=f"{account_type.value} {currency.value}",
            account_type=account_type,
            currency=currency,
            initial_balance=Decimal("0"),
            initial_balance_date=date(2026, 1, 1),
        )
    )


@pytest.fixture
def expense(services) -> MovementInput:
    category = services.categories.create("Alimentación", KakeiboGroup.SURVIVAL)
    return MovementInput(
        account_id=_account(services).id,
        kind=MovementKind.EXPENSE,
        amount=Decimal("5000"),
        occurred_on=date(2026, 1, 10),
        description="Feria",
        category_id=category.id,
    )


def test_create_expense_completes_derived_data(services, expense) -> None:
    tag = services.tags.create("casa")
    movement = services.movements.create(replace(expense, tag_ids=frozenset({tag.id})))
    assert movement.direction is MovementDirection.OUTFLOW
    assert movement.amount == Money(Decimal("5000"), CurrencyUnit.CLP)
    assert movement.category_name == "Alimentación"
    assert movement.kakeibo_group is KakeiboGroup.SURVIVAL
    assert movement.tags == (tag,)
    balance = services.accounts.get(expense.account_id).balance
    assert balance == Money(Decimal("-5000"), CurrencyUnit.CLP)


def test_amount_uses_the_account_currency(services, expense) -> None:
    dollars = _account(services, currency=CurrencyUnit.USD)
    movement = services.movements.create(
        replace(expense, account_id=dollars.id, amount=Decimal("10.50"))
    )
    assert movement.amount == Money(Decimal("10.50"), CurrencyUnit.USD)
    with pytest.raises(MoneyError):
        services.movements.create(replace(expense, amount=Decimal("10.50")))


def test_inactive_references_are_rejected_on_create(services, uow, expense) -> None:
    tag = services.tags.create("casa")
    services.tags.deactivate(tag.id)
    with pytest.raises(ValidationError, match="etiqueta"):
        services.movements.create(replace(expense, tag_ids=frozenset({tag.id})))

    services.categories.deactivate(expense.category_id)
    with pytest.raises(ValidationError, match="categoría"):
        services.movements.create(expense)

    services.accounts.deactivate(expense.account_id)
    with pytest.raises(ValidationError, match="cuenta"):
        services.movements.create(expense)
    assert uow.movements.rows == {}


def test_history_stays_editable_after_deactivating_references(services, expense) -> None:
    tag = services.tags.create("casa")
    data = replace(expense, tag_ids=frozenset({tag.id}))
    movement = services.movements.create(data)
    other = _account(services, AccountType.CASH)
    for service, entity_id in (
        (services.accounts, expense.account_id),
        (services.categories, expense.category_id),
        (services.tags, tag.id),
        (services.accounts, other.id),
    ):
        service.deactivate(entity_id)

    updated = services.movements.update(movement.id, replace(data, amount=Decimal("7000")))
    assert updated.amount.amount == Decimal("7000")
    with pytest.raises(ValidationError):
        services.movements.update(movement.id, replace(data, account_id=other.id))


@pytest.mark.parametrize("field", ["account_id", "category_id", "exchange_rate_id"])
def test_missing_references_are_reported(services, expense, field) -> None:
    with pytest.raises(NotFoundError):
        services.movements.create(replace(expense, **{field: 99}))


def test_missing_tag_is_reported(services, expense) -> None:
    with pytest.raises(NotFoundError):
        services.movements.create(replace(expense, tag_ids=frozenset({99})))


def test_income_requires_an_asset_account(services) -> None:
    credit = _account(services, AccountType.CREDIT)
    with pytest.raises(ValidationError):
        services.movements.create(
            MovementInput(credit.id, MovementKind.INCOME, Decimal("1"), date(2026, 1, 1))
        )


def test_direction_rules(services, expense) -> None:
    adjustment = replace(expense, kind=MovementKind.ADJUSTMENT, category_id=None)
    with pytest.raises(ValidationError):
        services.movements.create(adjustment)
    created = services.movements.create(replace(adjustment, direction=MovementDirection.INFLOW))
    assert created.direction is MovementDirection.INFLOW
    with pytest.raises(MovementValidationError):
        services.movements.create(replace(expense, direction=MovementDirection.INFLOW))
    with pytest.raises(ValidationError):
        services.movements.create(replace(adjustment, kind=MovementKind.TRANSFER_IN))


def test_delete_and_restore(services, uow, expense) -> None:
    movement = services.movements.create(expense)
    services.movements.delete(movement.id)
    services.movements.delete(movement.id)
    assert len(uow.movements.actions) == 2
    assert services.movements.search().total == 0
    assert services.accounts.get(expense.account_id).balance.is_zero
    with pytest.raises(ConflictError):
        services.movements.update(movement.id, expense)
    assert services.movements.restore(movement.id).is_deleted is False
    assert services.movements.search().total == 1


def test_transfer_legs_cannot_be_changed_directly(services, uow, expense) -> None:
    leg = uow.movements.save(
        Movement(
            account_id=expense.account_id,
            kind=MovementKind.TRANSFER_OUT,
            direction=MovementDirection.OUTFLOW,
            amount=Money(Decimal("1"), CurrencyUnit.CLP),
            occurred_on=date(2026, 1, 1),
            transfer_id=1,
        )
    )
    for action in (
        lambda: services.movements.update(leg.id, expense),
        lambda: services.movements.delete(leg.id),
        lambda: services.movements.restore(leg.id),
    ):
        with pytest.raises(ConflictError):
            action()


def test_search_pages_and_validates_limits(services, expense) -> None:
    for _ in range(3):
        services.movements.create(expense)
    page = services.movements.search(limit=2, offset=2)
    assert (len(page.items), page.total) == (1, 3)
    with pytest.raises(ValidationError):
        services.movements.search(limit=0)


def test_everything_in_one_page_is_not_counted_apart(services, uow, expense, monkeypatch) -> None:
    for _ in range(3):
        services.movements.create(expense)
    counted = []
    original = uow.movements.count
    monkeypatch.setattr(
        uow.movements, "count", lambda criteria: counted.append(1) or original(criteria)
    )
    assert (services.movements.search(limit=4).total, counted) == (3, [])
    # A full page may have more after it.
    assert (services.movements.search(limit=3).total, counted) == (3, [1])
    assert (services.movements.search(limit=2, offset=2).total, counted) == (3, [1, 1])
