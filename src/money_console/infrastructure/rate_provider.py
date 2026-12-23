from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import UTC, date, datetime
from decimal import Decimal

import httpx

from money_console.domain.enums import CurrencyUnit


class RateProviderError(Exception):
    """Raised when fetching external exchange rates fails."""


@dataclass(frozen=True, slots=True)
class RateFetchResult:
    rate_type: CurrencyUnit
    value_clp: Decimal
    effective_date: date
    fetched_at: datetime
    source: str


class RateProvider(ABC):
    @abstractmethod
    def fetch_rate(self, rate_type: CurrencyUnit, target_date: date) -> RateFetchResult:
        """Fetch exchange rate for given currency unit and target date."""


class FakeRateProvider(RateProvider):
    def __init__(self, rates: dict[tuple[CurrencyUnit, date], Decimal] | None = None) -> None:
        self.rates = rates or {}

    def fetch_rate(self, rate_type: CurrencyUnit, target_date: date) -> RateFetchResult:
        key = (rate_type, target_date)
        if key not in self.rates:
            raise RateProviderError(f"Fake rate not found for {rate_type.value} on {target_date}.")
        value = self.rates[key]
        now = datetime.now(UTC)
        return RateFetchResult(
            rate_type=rate_type,
            value_clp=value,
            effective_date=target_date,
            fetched_at=now,
            source="fake-provider",
        )


class MindicadorRateProvider(RateProvider):
    def __init__(
        self, base_url: str = "https://mindicador.cl/api", timeout_seconds: float = 5.0
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.timeout_seconds = timeout_seconds

    def fetch_rate(self, rate_type: CurrencyUnit, target_date: date) -> RateFetchResult:
        if rate_type not in (CurrencyUnit.USD, CurrencyUnit.UF):
            raise RateProviderError(f"Unsupported rate type for mindicador: {rate_type.value}")

        endpoint_key = "dolar" if rate_type is CurrencyUnit.USD else "uf"
        date_str = target_date.strftime("%d-%m-%Y")
        url = f"{self.base_url}/{endpoint_key}/{date_str}"

        try:
            with httpx.Client(timeout=self.timeout_seconds, follow_redirects=True) as client:
                response = client.get(url)
                response.raise_for_status()
                data = response.json()
        except httpx.HTTPStatusError as exc:
            raise RateProviderError(
                f"Mindicador HTTP error {exc.response.status_code} "
                f"for {rate_type.value} on {target_date}."
            ) from exc
        except Exception as exc:
            raise RateProviderError(
                f"Failed to connect to Mindicador API for {rate_type.value} on {target_date}: {exc}"
            ) from exc

        series = data.get("serie")
        if not isinstance(series, list) or not series:
            raise RateProviderError(
                f"Mindicador returned empty or invalid series for {rate_type.value}."
            )

        first_item = series[0]
        val = first_item.get("valor")
        if val is None:
            raise RateProviderError(f"Mindicador response missing 'valor' for {rate_type.value}.")

        try:
            value_clp = Decimal(str(val))
        except Exception as exc:
            raise RateProviderError(
                f"Invalid decimal value received from Mindicador: {val}"
            ) from exc

        now = datetime.now(UTC)
        return RateFetchResult(
            rate_type=rate_type,
            value_clp=value_clp,
            effective_date=target_date,
            fetched_at=now,
            source="mindicador.cl",
        )
