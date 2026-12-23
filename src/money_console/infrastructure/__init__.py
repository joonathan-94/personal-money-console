"""Infrastructure layer: database, logging, files, and external adapters."""

from __future__ import annotations

from money_console.infrastructure.exchange_rate_repository import ExchangeRateRepository
from money_console.infrastructure.rate_provider import (
    FakeRateProvider,
    MindicadorRateProvider,
    RateFetchResult,
    RateProvider,
    RateProviderError,
)

__all__ = [
    "ExchangeRateRepository",
    "FakeRateProvider",
    "MindicadorRateProvider",
    "RateFetchResult",
    "RateProvider",
    "RateProviderError",
]
