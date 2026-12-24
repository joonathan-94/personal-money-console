from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from uuid import UUID, uuid4

from money_console.domain.enums import (
    DomainError,
    MovementDirection,
    MovementKind,
)
from money_console.domain.money import Money


class MovementValidationError(DomainError):
    """Raised when a Movement validation rule fails."""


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
    id: int | None = None
    uuid: UUID = field(default_factory=uuid4)
    created_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    updated_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    deleted_at: datetime | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.kind, MovementKind):
            try:
                object.__setattr__(self, "kind", MovementKind(self.kind))
            except ValueError as exc:
                raise MovementValidationError(f"Invalid movement kind: {self.kind!r}") from exc

        if not isinstance(self.direction, MovementDirection):
            try:
                object.__setattr__(self, "direction", MovementDirection(self.direction))
            except ValueError as exc:
                raise MovementValidationError(
                    f"Invalid movement direction: {self.direction!r}"
                ) from exc

        if not self.amount.is_positive:
            raise MovementValidationError("Movement amount must be strictly positive.")

        if (
            self.kind in (MovementKind.EXPENSE, MovementKind.TRANSFER_OUT)
            and self.direction != MovementDirection.OUTFLOW
        ):
            raise MovementValidationError(
                f"{self.kind.value} movement must have OUTFLOW direction."
            )

        if (
            self.kind in (MovementKind.INCOME, MovementKind.TRANSFER_IN)
            and self.direction != MovementDirection.INFLOW
        ):
            raise MovementValidationError(f"{self.kind.value} movement must have INFLOW direction.")

        if self.kind == MovementKind.EXPENSE and self.category_id is None:
            raise MovementValidationError("EXPENSE movement requires an active category_id.")

        if self.kind != MovementKind.EXPENSE and self.category_id is not None:
            raise MovementValidationError(
                f"{self.kind.value} movement must not have a category_id."
            )

        if self.kind in (MovementKind.TRANSFER_OUT, MovementKind.TRANSFER_IN):
            if self.transfer_id is None:
                raise MovementValidationError(f"{self.kind.value} movement requires transfer_id.")
        elif self.transfer_id is not None:
            raise MovementValidationError(f"{self.kind.value} movement cannot have transfer_id.")

        if self.linked_transfer_id is not None and self.kind != MovementKind.EXPENSE:
            raise MovementValidationError(
                "linked_transfer_id is only allowed for EXPENSE fee movements."
            )

        if self.description is not None:
            cleaned = self.description.strip()
            self.description = cleaned if cleaned else None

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
        if self.kind in (MovementKind.TRANSFER_OUT, MovementKind.TRANSFER_IN):
            raise MovementValidationError(
                "Cannot delete an isolated transfer leg; delete the Transfer instead."
            )
        now = datetime.now(UTC)
        self.deleted_at = now
        self.updated_at = now

    def restore(self) -> None:
        self.deleted_at = None
        self.updated_at = datetime.now(UTC)
