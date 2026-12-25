from __future__ import annotations

from collections.abc import Callable
from types import TracebackType
from typing import Protocol, Self

from money_console.application.ports.repositories import (
    AccountRepositoryPort,
    CategoryRepositoryPort,
    ExchangeRateRepositoryPort,
    MovementRepositoryPort,
    TagRepositoryPort,
    TransferRepositoryPort,
)


class UnitOfWork(Protocol):
    """A single transaction. Leaving the block without commit() discards every change."""

    accounts: AccountRepositoryPort
    categories: CategoryRepositoryPort
    tags: TagRepositoryPort
    rates: ExchangeRateRepositoryPort
    movements: MovementRepositoryPort
    transfers: TransferRepositoryPort

    def __enter__(self) -> Self: ...

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None: ...

    def commit(self) -> None: ...


UnitOfWorkFactory = Callable[[], UnitOfWork]
