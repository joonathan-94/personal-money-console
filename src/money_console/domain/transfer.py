from __future__ import annotations

from dataclasses import dataclass, field, replace
from datetime import UTC, date, datetime
from uuid import UUID, uuid4

from money_console.domain.enums import DomainError, MovementDirection, MovementKind
from money_console.domain.money import Money
from money_console.domain.movement import Movement


class TransferValidationError(DomainError):
    """Raised when a Transfer validation rule fails."""


@dataclass(slots=True)
class Transfer:
    """Aggregate root of its two legs and optional fee.

    Those movements are always derived from the transfer, never edited on their own.
    """

    from_account_id: int
    to_account_id: int
    source_amount: Money
    destination_amount: Money
    occurred_on: date
    exchange_rate_id: int | None = None
    description: str | None = None
    id: int | None = None
    uuid: UUID = field(default_factory=uuid4)
    created_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    updated_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    deleted_at: datetime | None = None

    def __post_init__(self) -> None:
        if self.from_account_id == self.to_account_id:
            raise TransferValidationError("Elige dos cuentas distintas.")
        if not (self.source_amount.is_positive and self.destination_amount.is_positive):
            raise TransferValidationError(
                "El monto enviado y el recibido deben ser mayores que cero."
            )
        if self.is_cross_currency:
            if self.exchange_rate_id is None:
                raise TransferValidationError(
                    "Una transferencia entre monedas distintas requiere una tasa."
                )
        elif self.source_amount != self.destination_amount:
            raise TransferValidationError(
                "En la misma moneda, el monto recibido debe ser igual al enviado. "
                "Registra la diferencia como comisión."
            )
        elif self.exchange_rate_id is not None:
            raise TransferValidationError("Una transferencia en la misma moneda no usa tasa.")
        self.description = (self.description or "").strip() or None

    @property
    def is_cross_currency(self) -> bool:
        return self.source_amount.unit is not self.destination_amount.unit

    @property
    def is_deleted(self) -> bool:
        return self.deleted_at is not None

    def soft_delete(self) -> None:
        self.deleted_at = self.updated_at = datetime.now(UTC)

    def restore(self) -> None:
        self.deleted_at = None
        self.updated_at = datetime.now(UTC)

    def build_outgoing_leg(self, current: Movement | None = None) -> Movement:
        return self._build_movement(
            current,
            account_id=self.from_account_id,
            kind=MovementKind.TRANSFER_OUT,
            direction=MovementDirection.OUTFLOW,
            amount=self.source_amount,
            transfer_id=self.id,
        )

    def build_incoming_leg(self, current: Movement | None = None) -> Movement:
        return self._build_movement(
            current,
            account_id=self.to_account_id,
            kind=MovementKind.TRANSFER_IN,
            direction=MovementDirection.INFLOW,
            amount=self.destination_amount,
            transfer_id=self.id,
        )

    def build_fee(
        self, amount: Money, category_id: int | None, current: Movement | None = None
    ) -> Movement:
        """Build the expense for the fee, charged to the source account."""
        if amount.unit is not self.source_amount.unit:
            raise TransferValidationError("La comisión debe estar en la moneda de origen.")
        return self._build_movement(
            current,
            account_id=self.from_account_id,
            kind=MovementKind.EXPENSE,
            direction=MovementDirection.OUTFLOW,
            amount=amount,
            category_id=category_id,
            linked_transfer_id=self.id,
        )

    def _build_movement(self, current: Movement | None, **values: object) -> Movement:
        if self.id is None:
            raise TransferValidationError("The transfer must be stored before its movements.")
        shared = {
            "occurred_on": self.occurred_on,
            "description": self.description,
            "deleted_at": self.deleted_at,
        }
        if current is None:
            return Movement(**values, **shared)
        return replace(current, **values, **shared)
