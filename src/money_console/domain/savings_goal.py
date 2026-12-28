from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from decimal import Decimal
from uuid import UUID, uuid4

from money_console.domain.enums import (
    AllocationDirection,
    DomainError,
    GoalStatus,
)
from money_console.domain.money import Money
from money_console.domain.movement import Movement


class SavingsGoalValidationError(DomainError):
    """Raised when a SavingsGoal or GoalAllocation rule fails."""


@dataclass(slots=True)
class GoalAllocation:
    """Money assigned to a goal or taken from it. It never changes an account balance."""

    goal_id: int
    direction: AllocationDirection
    amount: Money
    occurred_on: date
    movement_id: int | None = None
    note: str | None = None
    id: int | None = None
    uuid: UUID = field(default_factory=uuid4)
    created_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    deleted_at: datetime | None = None

    def __post_init__(self) -> None:
        if not self.amount.is_positive:
            raise SavingsGoalValidationError("El monto debe ser mayor que cero.")
        self.note = (self.note or "").strip() or None

    @property
    def is_deleted(self) -> bool:
        return self.deleted_at is not None

    def matches(self, movement: Movement) -> bool:
        """Tell whether the movement can back this allocation, regardless of the amount."""
        return (
            movement.direction is self.direction.movement_direction
            and movement.amount.unit is self.amount.unit
        )


@dataclass(slots=True)
class SavingsGoal:
    """A savings target, backed by a real account or virtual when it has none."""

    name: str
    target_amount: Money
    target_date: date | None = None
    account_id: int | None = None
    status: GoalStatus = GoalStatus.ACTIVE
    id: int | None = None
    uuid: UUID = field(default_factory=uuid4)
    created_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    updated_at: datetime = field(default_factory=lambda: datetime.now(UTC))

    def __post_init__(self) -> None:
        self.name = self.name.strip()
        if not self.name:
            raise SavingsGoalValidationError("El nombre de la meta es obligatorio.")
        if len(self.name) > 120:
            raise SavingsGoalValidationError("El nombre de la meta admite hasta 120 caracteres.")
        if not self.target_amount.is_positive:
            raise SavingsGoalValidationError("El monto objetivo debe ser mayor que cero.")

    @property
    def is_open(self) -> bool:
        return self.status in (GoalStatus.ACTIVE, GoalStatus.ACHIEVED)

    @property
    def is_virtual(self) -> bool:
        return self.account_id is None

    def check_allocation(self, allocation: GoalAllocation, movement: Movement | None) -> None:
        """Validate an allocation about to be registered with the movement that backs it."""
        if not self.is_open:
            raise SavingsGoalValidationError(
                "La meta está cerrada o archivada. Reábrela para registrar aportes o retiros."
            )
        if allocation.amount.unit is not self.target_amount.unit:
            raise SavingsGoalValidationError("The allocation must use the goal currency.")
        if self.is_virtual:
            if movement is not None:
                raise SavingsGoalValidationError("Una meta sin cuenta no se vincula a movimientos.")
            return
        if movement is None:
            raise SavingsGoalValidationError("Elige el movimiento de la cuenta que lo respalda.")
        if (
            movement.is_deleted
            or movement.account_id != self.account_id
            or not allocation.matches(movement)
        ):
            raise SavingsGoalValidationError(
                "Ese movimiento no sirve para esta meta. Un aporte necesita dinero que entró "
                "a su cuenta y un retiro, dinero que salió."
            )

    def update_achievement(self, saved: Money) -> bool:
        """Mark an open goal as achieved or active again; tell whether it changed."""
        if not self.is_open:
            return False
        achieved = saved.amount >= self.target_amount.amount
        status = GoalStatus.ACHIEVED if achieved else GoalStatus.ACTIVE
        changed = status is not self.status
        self._set_status(status)
        return changed

    def close(self) -> None:
        self._set_status(GoalStatus.CLOSED)

    def archive(self) -> None:
        self._set_status(GoalStatus.ARCHIVED)

    def reopen(self, saved: Money) -> None:
        self._set_status(GoalStatus.ACTIVE)
        self.update_achievement(saved)

    def _set_status(self, status: GoalStatus) -> None:
        self.status = status
        self.updated_at = datetime.now(UTC)


@dataclass(frozen=True, slots=True)
class GoalProgress:
    saved: Money
    remaining: Money
    percent: Decimal


class GoalProgressCalculator:
    @staticmethod
    def calculate(target: Money, allocations: Iterable[GoalAllocation]) -> GoalProgress:
        """Add contributions and subtract withdrawals, ignoring deleted allocations."""
        saved = Money(Decimal(0), target.unit)
        for allocation in allocations:
            if allocation.is_deleted:
                continue
            if allocation.direction is AllocationDirection.CONTRIBUTION:
                saved += allocation.amount
            else:
                saved -= allocation.amount
        missing = max(target.amount - saved.amount, Decimal(0))
        percent = max(saved.amount * 100 / target.amount, Decimal(0))
        return GoalProgress(saved, Money(missing, target.unit), percent)
