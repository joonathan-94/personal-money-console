from __future__ import annotations

from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

from money_console.domain.enums import CurrencyUnit, DomainError

_PRECISION: dict[CurrencyUnit, int] = {
    CurrencyUnit.CLP: 0,
    CurrencyUnit.USD: 2,
    CurrencyUnit.UF: 4,
}


class MoneyError(DomainError):
    """Raised when a Money value or operation is invalid."""


def round_to_unit(amount: Decimal, unit: CurrencyUnit) -> Decimal:
    """Round an amount half up to the precision of the given currency unit."""
    return amount.quantize(Decimal(1).scaleb(-_PRECISION[unit]), rounding=ROUND_HALF_UP)


def _group_thousands(value: str) -> str:
    parts: list[str] = []
    while len(value) > 3:
        parts.insert(0, value[-3:])
        value = value[:-3]
    parts.insert(0, value)
    return ".".join(parts)


@dataclass(frozen=True, slots=True)
class Money:
    amount: Decimal
    unit: CurrencyUnit

    def __post_init__(self) -> None:
        if not isinstance(self.amount, Decimal):
            raise TypeError("Money.amount must be a Decimal; float is not allowed.")
        if not self.amount.is_finite():
            raise MoneyError("Money.amount must be finite.")

        unit = self.unit
        if not isinstance(unit, CurrencyUnit):
            try:
                unit = CurrencyUnit(unit)
            except ValueError as exc:
                raise MoneyError(f"Unsupported currency unit: {unit!r}") from exc
            object.__setattr__(self, "unit", unit)

        precision = _PRECISION[unit]
        quantized = round_to_unit(self.amount, unit)
        if self.amount != quantized:
            raise MoneyError(
                f"Amount {self.amount} exceeds precision for {unit.value} "
                f"({precision} decimal places)."
            )

    @property
    def is_zero(self) -> bool:
        return self.amount == 0

    @property
    def is_positive(self) -> bool:
        return self.amount > 0

    @property
    def is_negative(self) -> bool:
        return self.amount < 0

    def quantized(self) -> Decimal:
        return round_to_unit(self.amount, self.unit)

    def format(self) -> str:
        precision = _PRECISION[self.unit]
        value = self.quantized()
        sign = "-" if value < 0 else ""
        absolute = abs(value)
        integer_part, _, fractional_part = f"{absolute:.{precision}f}".partition(".")
        grouped = _group_thousands(integer_part)
        if self.unit is CurrencyUnit.CLP:
            return f"{sign}${grouped}"
        if self.unit is CurrencyUnit.USD:
            decimal_part = fractional_part or "00"
            return f"{sign}USD {grouped},{decimal_part}"
        decimal_part = fractional_part or "0000"
        return f"{sign}UF {grouped},{decimal_part}"

    def __str__(self) -> str:
        return self.format()

    def __add__(self, other: object) -> Money:
        if not isinstance(other, Money):
            return NotImplemented
        self._require_same_unit(other)
        return Money(self.amount + other.amount, self.unit)

    def __sub__(self, other: object) -> Money:
        if not isinstance(other, Money):
            return NotImplemented
        self._require_same_unit(other)
        return Money(self.amount - other.amount, self.unit)

    def __neg__(self) -> Money:
        return Money(-self.amount, self.unit)

    def _require_same_unit(self, other: Money) -> None:
        if self.unit is not other.unit:
            raise MoneyError(f"Cannot operate on {self.unit.value} and {other.unit.value}.")
