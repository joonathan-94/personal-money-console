from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from uuid import UUID, uuid4

from money_console.domain.credit_card import MAX_INSTALLMENTS, MIN_INSTALLMENTS
from money_console.domain.enums import (
    DomainError,
    MovementDirection,
    MovementKind,
    parse_member,
)
from money_console.domain.money import Money


class MovementValidationError(DomainError):
    """Raised when a Movement validation rule fails."""


_TRANSFER_LEGS = (MovementKind.TRANSFER_OUT, MovementKind.TRANSFER_IN)
# An adjustment may go either way.
_DIRECTIONS = {
    MovementKind.INCOME: MovementDirection.INFLOW,
    MovementKind.TRANSFER_IN: MovementDirection.INFLOW,
    MovementKind.EXPENSE: MovementDirection.OUTFLOW,
    MovementKind.TRANSFER_OUT: MovementDirection.OUTFLOW,
}


@dataclass(slots=True)
class Movement:
    account_id: int
    kind: MovementKind
    direction: MovementDirection
    amount: Money
    occurred_on: date
    description: str | None = None
    category_id: int | None = None
    transfer_id: int | None = None
    linked_transfer_id: int | None = None
    exchange_rate_id: int | None = None
    installments: int | None = None
    id: int | None = None
    uuid: UUID = field(default_factory=uuid4)
    created_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    updated_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    deleted_at: datetime | None = None

    def __post_init__(self) -> None:
        self.kind = parse_member(MovementKind, self.kind, MovementValidationError)
        self.direction = parse_member(MovementDirection, self.direction, MovementValidationError)
        if not self.amount.is_positive:
            raise MovementValidationError("El monto debe ser mayor que cero.")
        self._check_direction()
        self._check_category()
        self._check_transfer()
        self._check_installments()
        self.description = (self.description or "").strip() or None

    def _check_direction(self) -> None:
        expected = _DIRECTIONS.get(self.kind)
        if expected not in (None, self.direction):
            raise MovementValidationError(
                f"{self.kind.value} movement must have {expected.value} direction."
            )

    def _check_category(self) -> None:
        if self.kind is MovementKind.EXPENSE:
            if self.category_id is None:
                raise MovementValidationError("Un gasto requiere una categoría.")
        elif self.category_id is not None:
            raise MovementValidationError(
                f"{self.kind.value} movement must not have a category_id."
            )

    def _check_transfer(self) -> None:
        if self.kind in _TRANSFER_LEGS:
            if self.transfer_id is None:
                raise MovementValidationError(f"{self.kind.value} movement requires transfer_id.")
        elif self.transfer_id is not None:
            raise MovementValidationError(f"{self.kind.value} movement cannot have transfer_id.")
        if self.linked_transfer_id is not None and self.kind is not MovementKind.EXPENSE:
            raise MovementValidationError(
                "linked_transfer_id is only allowed for EXPENSE fee movements."
            )

    def _check_installments(self) -> None:
        if self.installments is None:
            return
        if self.kind is not MovementKind.EXPENSE:
            raise MovementValidationError("Solo un gasto se paga en cuotas.")
        if not MIN_INSTALLMENTS <= self.installments <= MAX_INSTALLMENTS:
            raise MovementValidationError(
                f"Las cuotas van de {MIN_INSTALLMENTS} a {MAX_INSTALLMENTS}."
            )

    @property
    def is_deleted(self) -> bool:
        return self.deleted_at is not None

    @property
    def counts_as_real_income(self) -> bool:
        return not self.is_deleted and self.kind == MovementKind.INCOME

    @property
    def counts_as_real_expense(self) -> bool:
        return not self.is_deleted and self.kind == MovementKind.EXPENSE

    def soft_delete(self) -> None:
        if self.kind in _TRANSFER_LEGS:
            raise MovementValidationError(
                "Cannot delete an isolated transfer leg; delete the Transfer instead."
            )
        now = datetime.now(UTC)
        self.deleted_at = now
        self.updated_at = now

    def restore(self) -> None:
        self.deleted_at = None
        self.updated_at = datetime.now(UTC)
