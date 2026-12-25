from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from decimal import Decimal
from uuid import UUID, uuid4

from money_console.domain.enums import CurrencyUnit, DomainError

MAX_RATE_DECIMALS = 6


class ExchangeRateValidationError(DomainError):
    """Raised when an ExchangeRate validation rule fails."""


@dataclass(frozen=True, slots=True)
class ExchangeRate:
    rate_type: CurrencyUnit
    value_clp: Decimal
    effective_date: date
    fetched_at: datetime
    source: str
    is_manual: bool
    id: int | None = None
    uuid: UUID = field(default_factory=uuid4)
    created_at: datetime = field(default_factory=lambda: datetime.now(UTC))

    def __post_init__(self) -> None:
        if self.rate_type not in (CurrencyUnit.USD, CurrencyUnit.UF):
            raise ExchangeRateValidationError(
                f"ExchangeRate rate_type must be USD or UF, got {self.rate_type!r}"
            )

        if not isinstance(self.value_clp, Decimal):
            raise TypeError("ExchangeRate.value_clp must be a Decimal; float is not allowed.")

        if not self.value_clp.is_finite() or self.value_clp <= 0:
            raise ExchangeRateValidationError("El valor de la tasa debe ser mayor que cero.")

        if self.value_clp != round(self.value_clp, MAX_RATE_DECIMALS):
            raise ExchangeRateValidationError(
                f"El valor de la tasa admite hasta {MAX_RATE_DECIMALS} decimales."
            )

        source = self.source.strip()
        if not source:
            raise ExchangeRateValidationError("La fuente de la tasa es obligatoria.")
        object.__setattr__(self, "source", source)
