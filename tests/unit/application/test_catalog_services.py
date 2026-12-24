from __future__ import annotations

from dataclasses import replace
from datetime import date
from decimal import Decimal

import pytest

from money_console.application import AccountInput, MovementInput
from money_console.application.errors import ConflictError, NotFoundError
from money_console.domain.account import AccountValidationError
from money_console.domain.enums import (
    AccountNature,
    AccountType,
    AuditAction,
    CurrencyUnit,
    KakeiboGroup,
    MovementKind,
)

CHECKING = AccountInput(
    name="Cuenta Vista",
    account_type=AccountType.CHECKING,
    currency=CurrencyUnit.CLP,
    initial_balance=Decimal("1000"),
    initial_balance_date=date(2026, 1, 1),
)


def test_account_nature_is_derived_from_type(services) -> None:
    assert services.accounts.create(CHECKING).nature is AccountNature.ASSET
    credit = replace(CHECKING, account_type=AccountType.CREDIT)
    assert services.accounts.create(credit).nature is AccountNature.LIABILITY
    with pytest.raises(AccountValidationError):
        services.accounts.create(replace(CHECKING, account_type=AccountType.OTHER))


def test_account_currency_is_locked_once_it_has_movements(services) -> None:
    account = services.accounts.create(CHECKING)
    in_dollars = replace(CHECKING, currency=CurrencyUnit.USD)
    assert services.accounts.update(account.id, in_dollars).currency is CurrencyUnit.USD
    services.accounts.update(account.id, CHECKING)

    movement = services.movements.create(
        MovementInput(account.id, MovementKind.INCOME, Decimal("500"), date(2026, 1, 2))
    )
    services.movements.delete(movement.id)  # Deleted movements can be restored, so they count.
    with pytest.raises(ConflictError):
        services.accounts.update(account.id, in_dollars)
    assert services.accounts.update(account.id, replace(CHECKING, name="Otra")).name == "Otra"


def test_account_deactivation_is_audited_once(services, uow) -> None:
    account = services.accounts.create(CHECKING)
    services.accounts.deactivate(account.id)
    assert services.accounts.deactivate(account.id).is_active is False
    assert services.accounts.list_all(active_only=True) == ()
    assert services.accounts.reactivate(account.id).is_active is True
    assert uow.accounts.actions == [None, AuditAction.DEACTIVATE, AuditAction.RESTORE]


def test_unknown_entities_are_reported(services) -> None:
    with pytest.raises(NotFoundError):
        services.accounts.get(99)
    with pytest.raises(NotFoundError):
        services.categories.deactivate(99)
    with pytest.raises(NotFoundError):
        services.tags.rename(99, "x")


def test_category_names_are_unique_ignoring_case(services) -> None:
    leisure = services.categories.create("Ocio", KakeiboGroup.OPTIONAL)
    other = services.categories.create("Salud", KakeiboGroup.SURVIVAL)
    with pytest.raises(ConflictError):
        services.categories.create(" OCIO ", KakeiboGroup.EXTRA)
    with pytest.raises(ConflictError):
        services.categories.update(other.id, "ocio", KakeiboGroup.SURVIVAL)
    renamed = services.categories.update(leisure.id, "OCIO", KakeiboGroup.EXTRA)
    assert (renamed.name, renamed.kakeibo_group) == ("OCIO", KakeiboGroup.EXTRA)


def test_tag_names_are_unique_ignoring_case(services) -> None:
    trip = services.tags.create("Viaje")
    with pytest.raises(ConflictError):
        services.tags.create("VIAJE")
    assert services.tags.rename(trip.id, "Verano").name == "verano"
    assert services.tags.deactivate(trip.id).is_active is False
    assert services.tags.list_all(active_only=True) == ()


def test_base_seed_keeps_user_changes(services) -> None:
    mine = services.categories.create("ocio", KakeiboGroup.EXTRA)
    services.categories.deactivate(mine.id)
    result = services.categories.apply_base_seed()
    assert (result.created, result.existing) == (10, 1)
    kept = next(c for c in services.categories.list_all() if c.id == mine.id)
    assert (kept.name, kept.kakeibo_group, kept.is_active) == ("ocio", KakeiboGroup.EXTRA, False)
    assert services.categories.apply_base_seed().created == 0
