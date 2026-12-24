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


class MovementKind(StrEnum):
    INCOME = "INCOME"
    EXPENSE = "EXPENSE"
    ADJUSTMENT = "ADJUSTMENT"
    TRANSFER_OUT = "TRANSFER_OUT"
    TRANSFER_IN = "TRANSFER_IN"


class MovementDirection(StrEnum):
    INFLOW = "INFLOW"
    OUTFLOW = "OUTFLOW"


class KakeiboGroup(StrEnum):
    SURVIVAL = "SURVIVAL"
    OPTIONAL = "OPTIONAL"
    CULTURE = "CULTURE"
    EXTRA = "EXTRA"


class AuditAction(StrEnum):
    CREATE = "CREATE"
    UPDATE = "UPDATE"
    SOFT_DELETE = "SOFT_DELETE"
    RESTORE = "RESTORE"
    DEACTIVATE = "DEACTIVATE"
    ARCHIVE = "ARCHIVE"
    IMPORT = "IMPORT"
    RESTORE_BACKUP = "RESTORE_BACKUP"


class DomainError(ValueError):
    """Raised when domain invariants or business rules are violated."""
