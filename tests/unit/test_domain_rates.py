from __future__ import annotations

from datetime import UTC, date, datetime
from decimal import Decimal

import pytest

from money_console.domain.conversion_service import CurrencyConversionService
from money_console.domain.enums import CurrencyUnit
from money_console.domain.exchange_rate import ExchangeRate, ExchangeRateValidationError
from money_console.domain.money import Money
from money_console.infrastructure.rate_provider import FakeRateProvider, RateProviderError


def test_exchange_rate_validation_valid() -> None:
    rate = ExchangeRate(
        rate_type=CurrencyUnit.USD,
        value_clp=Decimal("950.50"),
        effective_date=date(2026, 12, 1),
        fetched_at=datetime.now(UTC),
        source="manual",
        is_manual=True,
    )
    assert rate.rate_type is CurrencyUnit.USD
    assert rate.value_clp == Decimal("950.50")
    assert rate.is_manual is True


def test_exchange_rate_validation_invalid_type() -> None:
    with pytest.raises(ExchangeRateValidationError):
        ExchangeRate(
            rate_type=CurrencyUnit.CLP,  # Invalid rate_type (must be USD or UF)
            value_clp=Decimal("950.50"),
            effective_date=date(2026, 12, 1),
            fetched_at=datetime.now(UTC),
            source="manual",
            is_manual=True,
        )


def test_exchange_rate_validation_non_positive_value() -> None:
    with pytest.raises(ExchangeRateValidationError):
        ExchangeRate(
            rate_type=CurrencyUnit.UF,
            value_clp=Decimal("0"),
            effective_date=date(2026, 12, 1),
            fetched_at=datetime.now(UTC),
            source="manual",
            is_manual=True,
        )


def test_currency_conversion_service() -> None:
    rate = ExchangeRate(
        rate_type=CurrencyUnit.USD,
        value_clp=Decimal("900.00"),
        effective_date=date(2026, 12, 1),
        fetched_at=datetime.now(UTC),
        source="manual",
        is_manual=True,
    )

    usd = Money(Decimal("10.00"), CurrencyUnit.USD)
    clp = CurrencyConversionService.convert(usd, CurrencyUnit.CLP, rate)
    assert clp == Money(Decimal("9000"), CurrencyUnit.CLP)

    back_to_usd = CurrencyConversionService.convert(clp, CurrencyUnit.USD, rate)
    assert back_to_usd == usd


def test_fake_rate_provider() -> None:
    d = date(2026, 12, 1)
    provider = FakeRateProvider({(CurrencyUnit.UF, d): Decimal("38000.1234")})
    res = provider.fetch_rate(CurrencyUnit.UF, d)
    assert res.value_clp == Decimal("38000.1234")

    with pytest.raises(RateProviderError):
        provider.fetch_rate(CurrencyUnit.USD, d)


@pytest.mark.parametrize(
    ("amount", "source", "target", "rate_value", "expected"),
    [
        ("10000", "CLP", "USD", "900", "11.11"),
        ("10000", "CLP", "UF", "38000", "0.2632"),
        ("1", "USD", "CLP", "900.50", "901"),
    ],
)
def test_conversion_rounds_half_up_to_target_precision(
    amount: str, source: str, target: str, rate_value: str, expected: str
) -> None:
    source_unit, target_unit = CurrencyUnit(source), CurrencyUnit(target)
    rate = ExchangeRate(
        rate_type=target_unit if source_unit is CurrencyUnit.CLP else source_unit,
        value_clp=Decimal(rate_value),
        effective_date=date(2026, 12, 1),
        fetched_at=datetime.now(UTC),
        source="manual",
        is_manual=True,
    )
    converted = CurrencyConversionService.convert(
        Money(Decimal(amount), source_unit), target_unit, rate
    )
    assert converted == Money(Decimal(expected), target_unit)
