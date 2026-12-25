"""Application layer: use cases, ports, and orchestration."""

from __future__ import annotations

from dataclasses import dataclass

from money_console.application.account_service import AccountInput, AccountService
from money_console.application.category_service import CategoryService
from money_console.application.movement_service import MovementInput, MovementService
from money_console.application.ports import RateProvider, UnitOfWorkFactory
from money_console.application.rate_service import RateService
from money_console.application.tag_service import TagService
from money_console.application.transfer_service import TransferInput, TransferService


@dataclass(frozen=True, slots=True)
class AppServices:
    """Every use case available to the presentation layer."""

    accounts: AccountService
    categories: CategoryService
    tags: TagService
    rates: RateService
    movements: MovementService
    transfers: TransferService

    @classmethod
    def build(
        cls, uow_factory: UnitOfWorkFactory, rate_provider: RateProvider | None
    ) -> AppServices:
        return cls(
            accounts=AccountService(uow_factory),
            categories=CategoryService(uow_factory),
            tags=TagService(uow_factory),
            rates=RateService(uow_factory, rate_provider),
            movements=MovementService(uow_factory),
            transfers=TransferService(uow_factory),
        )


__all__ = [
    "AccountInput",
    "AccountService",
    "AppServices",
    "CategoryService",
    "MovementInput",
    "MovementService",
    "RateService",
    "TagService",
    "TransferInput",
    "TransferService",
]
