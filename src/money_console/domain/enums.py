from __future__ import annotations

from enum import StrEnum


class AccountType(StrEnum):
    CHECKING = "CHECKING"
    CASH = "CASH"
    SAVINGS = "SAVINGS"
    CREDIT = "CREDIT"
    OTHER = "OTHER"


class AccountNature(StrEnum):
    ASSET = "ASSET"
    LIABILITY = "LIABILITY"


class CurrencyUnit(StrEnum):
    CLP = "CLP"
    USD = "USD"
    UF = "UF"


class KakeiboGroup(StrEnum):
    SURVIVAL = "SURVIVAL"
    OPTIONAL = "OPTIONAL"
    CULTURE = "CULTURE"
    EXTRA = "EXTRA"


class DomainError(ValueError):
    """Raised when domain invariants or business rules are violated."""
