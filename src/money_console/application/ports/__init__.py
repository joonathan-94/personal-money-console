"""Interfaces implemented by the infrastructure layer."""

from __future__ import annotations

from money_console.application.ports.rate_provider import (
    RateFetchResult,
    RateProvider,
    RateProviderError,
)
from money_console.application.ports.repositories import (
    AccountRepositoryPort,
    BackupRepositoryPort,
    BackupTables,
    BudgetRepositoryPort,
    CategoryRepositoryPort,
    DatedAmount,
    ExchangeRateRepositoryPort,
    KakeiboReviewRepositoryPort,
    MonthlyPlanRepositoryPort,
    MovementFilter,
    MovementRepositoryPort,
    MovementRow,
    MovementTotal,
    PaidExpense,
    RecurringRepositoryPort,
    ReportFilter,
    ResolvedRecord,
    SavingsGoalRepositoryPort,
    TagRepositoryPort,
    TransferRepositoryPort,
)
from money_console.application.ports.unit_of_work import UnitOfWork, UnitOfWorkFactory

__all__ = [
    "AccountRepositoryPort",
    "BackupRepositoryPort",
    "BackupTables",
    "BudgetRepositoryPort",
    "CategoryRepositoryPort",
    "DatedAmount",
    "ExchangeRateRepositoryPort",
    "KakeiboReviewRepositoryPort",
    "MonthlyPlanRepositoryPort",
    "MovementFilter",
    "MovementRepositoryPort",
    "MovementRow",
    "MovementTotal",
    "PaidExpense",
    "RateFetchResult",
    "RateProvider",
    "RateProviderError",
    "RecurringRepositoryPort",
    "ReportFilter",
    "ResolvedRecord",
    "SavingsGoalRepositoryPort",
    "TagRepositoryPort",
    "TransferRepositoryPort",
    "UnitOfWork",
    "UnitOfWorkFactory",
]
