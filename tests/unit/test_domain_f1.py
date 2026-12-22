from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from money_console.domain.account import Account, AccountValidationError
from money_console.domain.category import Category, CategoryValidationError
from money_console.domain.enums import AccountNature, AccountType, KakeiboGroup
from money_console.domain.money import CurrencyUnit, Money
from money_console.domain.tag import Tag, TagValidationError


def test_account_creation_valid() -> None:
    acc = Account(
        name="Cuenta Corriente",
        account_type=AccountType.CHECKING,
        nature=AccountNature.ASSET,
        currency=CurrencyUnit.CLP,
        initial_balance=Money(Decimal("100000"), CurrencyUnit.CLP),
        initial_balance_date=date(2026, 1, 1),
    )
    assert acc.name == "Cuenta Corriente"
    assert acc.account_type is AccountType.CHECKING
    assert acc.nature is AccountNature.ASSET
    assert acc.currency is CurrencyUnit.CLP
    assert acc.initial_balance.amount == Decimal("100000")
    assert acc.is_active is True


def test_account_validation_blank_name() -> None:
    with pytest.raises(AccountValidationError):
        Account(
            name="   ",
            account_type=AccountType.CHECKING,
            nature=AccountNature.ASSET,
            currency=CurrencyUnit.CLP,
            initial_balance=Money(Decimal("0"), CurrencyUnit.CLP),
            initial_balance_date=date(2026, 1, 1),
        )


def test_account_validation_credit_requires_liability() -> None:
    with pytest.raises(AccountValidationError):
        Account(
            name="Tarjeta Crédito",
            account_type=AccountType.CREDIT,
            nature=AccountNature.ASSET,  # Invalid for CREDIT
            currency=CurrencyUnit.CLP,
            initial_balance=Money(Decimal("0"), CurrencyUnit.CLP),
            initial_balance_date=date(2026, 1, 1),
        )


def test_account_validation_currency_mismatch() -> None:
    with pytest.raises(AccountValidationError):
        Account(
            name="Cuenta USD",
            account_type=AccountType.SAVINGS,
            nature=AccountNature.ASSET,
            currency=CurrencyUnit.USD,
            initial_balance=Money(Decimal("1000"), CurrencyUnit.CLP),  # Mismatch
            initial_balance_date=date(2026, 1, 1),
        )


def test_category_creation_valid() -> None:
    cat = Category(name="Alimentación", kakeibo_group=KakeiboGroup.SURVIVAL)
    assert cat.name == "Alimentación"
    assert cat.kakeibo_group is KakeiboGroup.SURVIVAL
    assert cat.is_active is True


def test_category_validation_blank_name() -> None:
    with pytest.raises(CategoryValidationError):
        Category(name="", kakeibo_group=KakeiboGroup.SURVIVAL)


def test_tag_creation_normalization() -> None:
    tag = Tag(name="  Viaje Verano  ")
    assert tag.name == "viaje verano"
    assert tag.is_active is True


def test_tag_validation_blank_name() -> None:
    with pytest.raises(TagValidationError):
        Tag(name="   ")
