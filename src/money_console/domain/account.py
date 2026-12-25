from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from uuid import UUID, uuid4

from money_console.domain.enums import AccountNature, AccountType, DomainError
from money_console.domain.money import CurrencyUnit, Money


class AccountValidationError(DomainError):
    """Raised when an Account validation rule fails."""


@dataclass(slots=True)
class Account:
    name: str
    account_type: AccountType
    nature: AccountNature
    currency: CurrencyUnit
    initial_balance: Money
    initial_balance_date: date
    id: int | None = None
    uuid: UUID = field(default_factory=uuid4)
    is_active: bool = True
    created_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    updated_at: datetime = field(default_factory=lambda: datetime.now(UTC))

    def __post_init__(self) -> None:
        self.name = self.name.strip()
        if not self.name:
            raise AccountValidationError("El nombre de la cuenta es obligatorio.")
        if len(self.name) > 120:
            raise AccountValidationError("El nombre de la cuenta admite hasta 120 caracteres.")

        if not isinstance(self.account_type, AccountType):
            try:
                object.__setattr__(self, "account_type", AccountType(self.account_type))
            except ValueError as exc:
                raise AccountValidationError(
                    f"Invalid account type: {self.account_type!r}"
                ) from exc

        if not isinstance(self.nature, AccountNature):
            try:
                object.__setattr__(self, "nature", AccountNature(self.nature))
            except ValueError as exc:
                raise AccountValidationError(f"Invalid account nature: {self.nature!r}") from exc

        if not isinstance(self.currency, CurrencyUnit):
            try:
                object.__setattr__(self, "currency", CurrencyUnit(self.currency))
            except ValueError as exc:
                raise AccountValidationError(f"Invalid currency unit: {self.currency!r}") from exc

        if self.account_type is AccountType.CREDIT and self.nature is not AccountNature.LIABILITY:
            raise AccountValidationError("Una tarjeta de crédito debe ser una cuenta de pasivo.")

        if (
            self.account_type in (AccountType.CHECKING, AccountType.CASH, AccountType.SAVINGS)
            and self.nature is not AccountNature.ASSET
        ):
            raise AccountValidationError(
                "Las cuentas corrientes, de efectivo y de ahorro deben ser de activo."
            )

        if self.initial_balance.unit is not self.currency:
            raise AccountValidationError(
                f"Initial balance currency ({self.initial_balance.unit.value}) "
                f"must match account currency ({self.currency.value})."
            )

    def activate(self) -> None:
        self.is_active = True
        self.updated_at = datetime.now(UTC)

    def deactivate(self) -> None:
        self.is_active = False
        self.updated_at = datetime.now(UTC)
