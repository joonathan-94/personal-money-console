from __future__ import annotations

from decimal import Decimal

import pytest

from money_console.domain.money import CurrencyUnit, Money, MoneyError


def test_format_clp_basic_and_grouping() -> None:
    assert Money(Decimal("500"), CurrencyUnit.CLP).format() == "$500"
    assert Money(Decimal("15000"), CurrencyUnit.CLP).format() == "$15.000"
    assert Money(Decimal("1000000"), CurrencyUnit.CLP).format() == "$1.000.000"


def test_format_clp_negative() -> None:
    assert Money(Decimal("-15000"), CurrencyUnit.CLP).format() == "-$15.000"


def test_format_usd_and_uf() -> None:
    assert Money(Decimal("1234.56"), CurrencyUnit.USD).format() == "USD 1.234,56"
    assert Money(Decimal("38500.1234"), CurrencyUnit.UF).format() == "UF 38.500,1234"


def test_float_is_rejected() -> None:
    with pytest.raises(TypeError):
        Money(15000.0, CurrencyUnit.CLP)  # type: ignore[arg-type]


def test_precision_enforced_per_unit() -> None:
    with pytest.raises(MoneyError):
        Money(Decimal("15000.5"), CurrencyUnit.CLP)
    with pytest.raises(MoneyError):
        Money(Decimal("1234.567"), CurrencyUnit.USD)
    with pytest.raises(MoneyError):
        Money(Decimal("38500.12345"), CurrencyUnit.UF)


def test_arithmetic_same_unit() -> None:
    a = Money(Decimal("10000"), CurrencyUnit.CLP)
    b = Money(Decimal("2500"), CurrencyUnit.CLP)
    assert (a + b).format() == "$12.500"
    assert (a - b).format() == "$7.500"
    assert (-b).format() == "-$2.500"


def test_arithmetic_different_unit_raises() -> None:
    clp = Money(Decimal("1000"), CurrencyUnit.CLP)
    usd = Money(Decimal("1.00"), CurrencyUnit.USD)
    with pytest.raises(MoneyError):
        _ = clp + usd


def test_properties() -> None:
    zero = Money(Decimal("0"), CurrencyUnit.CLP)
    pos = Money(Decimal("100"), CurrencyUnit.CLP)
    neg = Money(Decimal("-100"), CurrencyUnit.CLP)
    assert zero.is_zero and not pos.is_zero
    assert pos.is_positive
    assert neg.is_negative
