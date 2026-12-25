from __future__ import annotations

from datetime import date
from decimal import Decimal

import httpx
import pytest

from money_console.domain import enums, money
from money_console.infrastructure.rate_provider import MindicadorRateProvider, RateProviderError


def test_currency_unit_has_a_single_definition() -> None:
    assert money.CurrencyUnit is enums.CurrencyUnit


@pytest.mark.parametrize(
    ("unit", "endpoint"),
    [(money.CurrencyUnit.USD, "dolar"), (money.CurrencyUnit.UF, "uf")],
)
def test_mindicador_requests_matching_endpoint(monkeypatch, unit, endpoint) -> None:
    requested: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requested.append(request.url.path)
        return httpx.Response(200, json={"serie": [{"valor": 950.5}]})

    real_client = httpx.Client
    monkeypatch.setattr(
        httpx,
        "Client",
        lambda **kwargs: real_client(transport=httpx.MockTransport(handler), **kwargs),
    )
    result = MindicadorRateProvider().fetch_rate(unit, date(2026, 12, 1))

    assert requested == [f"/api/{endpoint}/01-12-2026"]
    assert result.rate_type is unit
    assert result.value_clp == Decimal("950.5")


def test_mindicador_timeout_does_not_blame_the_connection(monkeypatch) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("timeout", request=request)

    real_client = httpx.Client
    monkeypatch.setattr(
        httpx,
        "Client",
        lambda **kwargs: real_client(transport=httpx.MockTransport(handler), **kwargs),
    )
    with pytest.raises(RateProviderError, match="no respondió a tiempo"):
        MindicadorRateProvider().fetch_rate(money.CurrencyUnit.USD, date(2026, 12, 1))
