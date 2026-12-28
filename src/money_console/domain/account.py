from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from uuid import UUID, uuid4

from money_console.domain.enums import AccountNature, AccountType, DomainError, parse_member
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

        error = AccountValidationError
        self.account_type = parse_member(AccountType, self.account_type, error)
        self.nature = parse_member(AccountNature, self.nature, error)
        self.currency = parse_member(CurrencyUnit, self.currency, error)
        self._check_nature()
        if self.initial_balance.unit is not self.currency:
            raise AccountValidationError(
                f"Initial balance currency ({self.initial_balance.unit.value}) "
                f"must match account currency ({self.currency.value})."
            )

    def _check_nature(self) -> None:
        if self.account_type is AccountType.CREDIT and self.nature is not AccountNature.LIABILITY:
            raise AccountValidationError("Una tarjeta de crédito es dinero que debes.")

        if (
            self.account_type in (AccountType.CHECKING, AccountType.CASH, AccountType.SAVINGS)
            and self.nature is not AccountNature.ASSET
        ):
            raise AccountValidationError(
                "Una cuenta corriente, de efectivo o de ahorro es dinero que tienes."
            )

    def activate(self) -> None:
        self.is_active = True
        self.updated_at = datetime.now(UTC)

    def deactivate(self) -> None:
        self.is_active = False
        self.updated_at = datetime.now(UTC)
