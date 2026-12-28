from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from money_console.application import AppServices
from money_console.application.errors import (
    ExternalRatesDisabledError,
    NotFoundError,
    ValidationError,
)
from money_console.application.ports import RateProviderError
from money_console.domain.enums import CurrencyUnit
from money_console.domain.exchange_rate import ExchangeRateValidationError
from money_console.domain.money import Money
from money_console.infrastructure.rate_provider import FakeRateProvider

DAY = date(2026, 12, 1)


def test_external_rate_is_stored_only_after_confirmation(uow) -> None:
    provider = FakeRateProvider({(CurrencyUnit.USD, DAY): Decimal("950.5")})
    rates = AppServices.build(lambda: uow, provider).rates
    result = rates.fetch_external(CurrencyUnit.USD, DAY)
    assert rates.list_all() == ()

    stored = rates.register_fetched(result)
    assert (stored.value_clp, stored.source) == (Decimal("950.5"), "fake-provider")
    assert stored.is_manual is False


def test_manual_entry_works_when_the_provider_fails(uow) -> None:
    rates = AppServices.build(lambda: uow, FakeRateProvider()).rates
    with pytest.raises(RateProviderError):
        rates.fetch_external(CurrencyUnit.UF, DAY)
    assert rates.register_manual(CurrencyUnit.UF, Decimal("38000.12"), DAY).is_manual is True


def test_external_rates_can_be_disabled(services) -> None:
    assert services.rates.external_rates_enabled is False
    with pytest.raises(ExternalRatesDisabledError):
        services.rates.fetch_external(CurrencyUnit.USD, DAY)


def test_conversion_keeps_the_rate_used(services) -> None:
    old = services.rates.register_manual(CurrencyUnit.USD, Decimal("900"), date(2026, 11, 1))
    services.rates.register_manual(CurrencyUnit.USD, Decimal("1000"), DAY)
    result = services.rates.convert(
        Money(Decimal("10000"), CurrencyUnit.CLP), CurrencyUnit.USD, date(2026, 11, 15)
    )
    assert result.converted == Money(Decimal("11.11"), CurrencyUnit.USD)
    assert result.rate.exchange_rate_id == old.id


def test_conversion_errors(services) -> None:
    clp = Money(Decimal("1"), CurrencyUnit.CLP)
    with pytest.raises(NotFoundError):
        services.rates.convert(clp, CurrencyUnit.UF, DAY)
    with pytest.raises(ValidationError):
        services.rates.convert(clp, CurrencyUnit.CLP, DAY)
    with pytest.raises(ValidationError):
        services.rates.convert(Money(Decimal("1"), CurrencyUnit.USD), CurrencyUnit.UF, DAY)


def test_rate_rejects_more_than_six_decimals(services) -> None:
    with pytest.raises(ExchangeRateValidationError):
        services.rates.register_manual(CurrencyUnit.USD, Decimal("900.1234567"), DAY)


def test_a_long_history_can_be_cut(services) -> None:
    for day in range(1, 6):
        services.rates.register_manual(CurrencyUnit.USD, Decimal(900 + day), date(2026, 1, day))
    assert len(services.rates.list_all()) == 5
    assert len(services.rates.list_all(limit=2)) == 2
