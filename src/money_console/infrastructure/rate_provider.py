from __future__ import annotations

from datetime import UTC, date, datetime
from decimal import Decimal

from money_console.application.ports.rate_provider import (
    RateFetchResult,
    RateProvider,
    RateProviderError,
)
from money_console.domain.enums import CurrencyUnit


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
        import httpx  # Slow to load, and most sessions never ask for a rate.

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
        except httpx.TimeoutException as exc:
            raise RateProviderError(
                "mindicador.cl no respondió a tiempo. Inténtalo más tarde o ingresa la tasa "
                "manualmente."
            ) from exc
        except httpx.HTTPStatusError as exc:
            raise RateProviderError(
                f"mindicador.cl respondió con el error {exc.response.status_code} "
                f"al consultar {rate_type.value}."
            ) from exc
        except Exception as exc:
            raise RateProviderError(
                "No se pudo consultar mindicador.cl. Revisa tu conexión a Internet."
            ) from exc

        series = data.get("serie")
        if not isinstance(series, list) or not series:
            raise RateProviderError(
                f"mindicador.cl no tiene un valor de {rate_type.value} "
                f"para el {target_date:%d-%m-%Y}. "
                "Los fines de semana y feriados no hay dólar observado."
            )

        first_item = series[0]
        val = first_item.get("valor")
        if val is None:
            raise RateProviderError("La respuesta de mindicador.cl no incluye el valor.")

        try:
            value_clp = Decimal(str(val))
        except Exception as exc:
            raise RateProviderError("mindicador.cl entregó un valor que no es numérico.") from exc

        now = datetime.now(UTC)
        return RateFetchResult(
            rate_type=rate_type,
            value_clp=value_clp,
            effective_date=target_date,
            fetched_at=now,
            source="mindicador.cl",
        )
