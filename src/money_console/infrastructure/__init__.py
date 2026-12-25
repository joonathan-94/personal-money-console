"""Infrastructure layer: database, logging, files, and external adapters."""

from __future__ import annotations

from money_console.infrastructure.account_repository import AccountRepository
from money_console.infrastructure.backup_repository import BackupRepository
from money_console.infrastructure.budget_repository import BudgetRepository
from money_console.infrastructure.category_repository import CategoryRepository
from money_console.infrastructure.exchange_rate_repository import ExchangeRateRepository
from money_console.infrastructure.kakeibo_review_repository import KakeiboReviewRepository
from money_console.infrastructure.movement_repository import MovementRepository
from money_console.infrastructure.rate_provider import (
    FakeRateProvider,
    MindicadorRateProvider,
    RateFetchResult,
    RateProvider,
    RateProviderError,
)
from money_console.infrastructure.savings_goal_repository import SavingsGoalRepository
from money_console.infrastructure.tag_repository import TagRepository
from money_console.infrastructure.transfer_repository import TransferRepository
from money_console.infrastructure.unit_of_work import SqlAlchemyUnitOfWork

__all__ = [
    "AccountRepository",
    "BackupRepository",
    "BudgetRepository",
    "CategoryRepository",
    "ExchangeRateRepository",
    "FakeRateProvider",
    "KakeiboReviewRepository",
    "MindicadorRateProvider",
    "MovementRepository",
    "RateFetchResult",
    "RateProvider",
    "RateProviderError",
    "SavingsGoalRepository",
    "SqlAlchemyUnitOfWork",
    "TagRepository",
    "TransferRepository",
]
