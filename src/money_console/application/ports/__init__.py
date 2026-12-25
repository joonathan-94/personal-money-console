"""Interfaces implemented by the infrastructure layer."""

from __future__ import annotations

from money_console.application.ports.rate_provider import (
    RateFetchResult,
    RateProvider,
    RateProviderError,
)
from money_console.application.ports.repositories import (
    AccountRepositoryPort,
    CategoryRepositoryPort,
    ExchangeRateRepositoryPort,
    MovementFilter,
    MovementRepositoryPort,
    TagRepositoryPort,
    TransferRepositoryPort,
)
from money_console.application.ports.unit_of_work import UnitOfWork, UnitOfWorkFactory

__all__ = [
    "AccountRepositoryPort",
    "CategoryRepositoryPort",
    "ExchangeRateRepositoryPort",
    "MovementFilter",
    "MovementRepositoryPort",
    "RateFetchResult",
    "RateProvider",
    "RateProviderError",
    "TagRepositoryPort",
    "TransferRepositoryPort",
    "UnitOfWork",
    "UnitOfWorkFactory",
]
