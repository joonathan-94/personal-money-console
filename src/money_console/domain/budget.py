from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime
from decimal import Decimal
from uuid import UUID, uuid4

from money_console.domain.enums import (
    BudgetAlert,
    BudgetScope,
    BudgetStatus,
    DomainError,
    KakeiboGroup,
)
from money_console.domain.money import Money
from money_console.domain.period import Period

DEFAULT_ALERT_THRESHOLD = 80


class BudgetValidationError(DomainError):
    """Raised when a Budget validation rule fails."""


@dataclass(slots=True)
class Budget:
    """Planned spending of a month for one Kakeibo group or one category.

    `closed_actual_amount` keeps the spending known when the period was closed, so later
    changes in movements, categories or rates do not rewrite history.
    """

    period: Period
    planned_amount: Money
    kakeibo_group: KakeiboGroup | None = None
    category_id: int | None = None
    status: BudgetStatus = BudgetStatus.OPEN
    closed_actual_amount: Money | None = None
    id: int | None = None
    uuid: UUID = field(default_factory=uuid4)
    created_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    updated_at: datetime = field(default_factory=lambda: datetime.now(UTC))

    def __post_init__(self) -> None:
        if (self.kakeibo_group is None) == (self.category_id is None):
            raise BudgetValidationError("Elige un grupo Kakeibo o una categoría.")
        if not self.planned_amount.is_positive:
            raise BudgetValidationError("El monto planificado debe ser mayor que cero.")
        if (self.status is BudgetStatus.CLOSED) != (self.closed_actual_amount is not None):
            raise BudgetValidationError("Only closed budgets keep their actual amount.")
        if (
            self.closed_actual_amount is not None
            and self.closed_actual_amount.unit is not self.planned_amount.unit
        ):
            raise BudgetValidationError("Both budget amounts must share the currency.")

    @property
    def scope(self) -> BudgetScope:
        return BudgetScope.CATEGORY if self.kakeibo_group is None else BudgetScope.GROUP

    @property
    def is_closed(self) -> bool:
        return self.status is BudgetStatus.CLOSED

    def covers(self, category_id: int, group: KakeiboGroup) -> bool:
        return self.category_id == category_id or self.kakeibo_group is group

    def close(self, actual: Money) -> None:
        if self.is_closed:
            raise BudgetValidationError("El presupuesto ya está cerrado.")
        if actual.unit is not self.planned_amount.unit:
            raise BudgetValidationError("Both budget amounts must share the currency.")
        self.status = BudgetStatus.CLOSED
        self.closed_actual_amount = actual
        self.updated_at = datetime.now(UTC)

    def reopen(self) -> None:
        self.status = BudgetStatus.OPEN
        self.closed_actual_amount = None
        self.updated_at = datetime.now(UTC)


@dataclass(frozen=True, slots=True)
class BudgetProgress:
    actual: Money
    remaining: Money
    percent: Decimal
    alert: BudgetAlert


class BudgetProgressCalculator:
    @staticmethod
    def calculate(
        planned: Money, actual: Money, alert_threshold: int = DEFAULT_ALERT_THRESHOLD
    ) -> BudgetProgress:
        percent = actual.amount * 100 / planned.amount
        if actual.amount > planned.amount:
            alert = BudgetAlert.EXCEEDED
        elif percent >= alert_threshold:
            alert = BudgetAlert.NEAR_LIMIT
        else:
            alert = BudgetAlert.NONE
        return BudgetProgress(actual, planned - actual, percent, alert)
