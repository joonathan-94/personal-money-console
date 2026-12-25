from __future__ import annotations

from types import TracebackType
from typing import Self

from sqlalchemy.exc import DataError, IntegrityError, InterfaceError, OperationalError
from sqlalchemy.orm import Session, sessionmaker

from money_console.application.errors import (
    ConflictError,
    DatabaseUnavailableError,
    ValidationError,
)
from money_console.infrastructure.account_repository import AccountRepository
from money_console.infrastructure.backup_repository import BackupRepository
from money_console.infrastructure.budget_repository import BudgetRepository
from money_console.infrastructure.category_repository import CategoryRepository
from money_console.infrastructure.exchange_rate_repository import ExchangeRateRepository
from money_console.infrastructure.kakeibo_review_repository import KakeiboReviewRepository
from money_console.infrastructure.movement_repository import MovementRepository
from money_console.infrastructure.savings_goal_repository import SavingsGoalRepository
from money_console.infrastructure.tag_repository import TagRepository
from money_console.infrastructure.transfer_repository import TransferRepository


class SqlAlchemyUnitOfWork:
    """Owns one session, so each instance must stay within a single thread."""

    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._session_factory = session_factory

    def __enter__(self) -> Self:
        self._session = self._session_factory()
        self.accounts = AccountRepository(self._session)
        self.categories = CategoryRepository(self._session)
        self.tags = TagRepository(self._session)
        self.rates = ExchangeRateRepository(self._session)
        self.movements = MovementRepository(self._session)
        self.transfers = TransferRepository(self._session)
        self.budgets = BudgetRepository(self._session)
        self.goals = SavingsGoalRepository(self._session)
        self.reviews = KakeiboReviewRepository(self._session)
        self.backups = BackupRepository(self._session)
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        # Closing the session rolls back whatever was not committed.
        self._session.close()
        if isinstance(exc, IntegrityError):
            raise ConflictError("La operación entra en conflicto con datos existentes.") from exc
        if isinstance(exc, DataError):
            raise ValidationError("Un valor es demasiado grande para guardarlo.") from exc
        if isinstance(exc, OperationalError | InterfaceError):
            raise DatabaseUnavailableError(
                "No hay conexión con PostgreSQL. Comprueba que el servicio esté iniciado "
                "e inténtalo de nuevo."
            ) from exc

    def commit(self) -> None:
        self._session.commit()
