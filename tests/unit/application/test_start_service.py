from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from money_console.application import AccountInput
from money_console.application.base_seed import BASE_CATEGORIES
from money_console.application.labels import KAKEIBO_GROUP_HINTS
from money_console.domain.account import AccountValidationError
from money_console.domain.enums import AccountType, CurrencyUnit, KakeiboGroup


def _input(name: str = "Cuenta vista") -> AccountInput:
    return AccountInput(
        name, AccountType.CHECKING, CurrencyUnit.CLP, Decimal(5000), date(2026, 1, 1)
    )


@pytest.mark.parametrize("with_categories", [True, False])
def test_start_creates_the_first_account(services, with_categories) -> None:
    account = services.start.start(_input(), with_categories=with_categories)
    assert str(account.balance) == "$5.000"
    assert [a.name for a in services.accounts.list_all()] == ["Cuenta vista"]
    expected = len(BASE_CATEGORIES) if with_categories else 0
    assert len(services.categories.list_all()) == expected


def test_start_keeps_the_categories_already_there(services) -> None:
    services.categories.create("Salud", KakeiboGroup.EXTRA)
    services.start.start(_input(), with_categories=True)
    categories = {c.name: c.kakeibo_group for c in services.categories.list_all()}
    assert len(categories) == len(BASE_CATEGORIES)
    assert categories["Salud"] is KakeiboGroup.EXTRA


def test_an_invalid_account_leaves_nothing_behind(services) -> None:
    with pytest.raises(AccountValidationError):
        services.start.start(_input("  "), with_categories=True)
    assert services.accounts.list_all() == ()
    assert services.categories.list_all() == ()


def test_every_group_is_explained() -> None:
    assert set(KAKEIBO_GROUP_HINTS) == set(KakeiboGroup)
