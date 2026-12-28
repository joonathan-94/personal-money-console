from __future__ import annotations

from enum import Enum, StrEnum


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


class BudgetScope(StrEnum):
    GROUP = "GROUP"
    CATEGORY = "CATEGORY"


class BudgetStatus(StrEnum):
    OPEN = "OPEN"
    CLOSED = "CLOSED"


class BudgetAlert(StrEnum):
    """Derived from the spending; it is never stored."""

    NONE = "NONE"
    NEAR_LIMIT = "NEAR_LIMIT"
    EXCEEDED = "EXCEEDED"


class GoalStatus(StrEnum):
    ACTIVE = "ACTIVE"
    ACHIEVED = "ACHIEVED"
    ARCHIVED = "ARCHIVED"
    CLOSED = "CLOSED"


class AllocationDirection(StrEnum):
    CONTRIBUTION = "CONTRIBUTION"
    WITHDRAWAL = "WITHDRAWAL"

    @property
    def movement_direction(self) -> MovementDirection:
        """Direction of the account movements that can back the allocation."""
        if self is AllocationDirection.CONTRIBUTION:
            return MovementDirection.INFLOW
        return MovementDirection.OUTFLOW


class RecurringKind(StrEnum):
    INCOME = "INCOME"
    EXPENSE = "EXPENSE"
    TRANSFER = "TRANSFER"


class Frequency(StrEnum):
    WEEKLY = "WEEKLY"
    MONTHLY = "MONTHLY"
    YEARLY = "YEARLY"


class ResolutionStatus(StrEnum):
    """What the user decided about a date of a recurring item."""

    CONFIRMED = "CONFIRMED"
    SKIPPED = "SKIPPED"


class AuditAction(StrEnum):
    CREATE = "CREATE"
    UPDATE = "UPDATE"
    DELETE = "DELETE"
    SOFT_DELETE = "SOFT_DELETE"
    RESTORE = "RESTORE"
    DEACTIVATE = "DEACTIVATE"
    ARCHIVE = "ARCHIVE"
    IMPORT = "IMPORT"
    RESTORE_BACKUP = "RESTORE_BACKUP"


class DomainError(ValueError):
    """Raised when domain invariants or business rules are violated."""


def parse_member[E: Enum](kind: type[E], value: object, error: type[DomainError]) -> E:
    """Accept the text that is stored for a member as well as the member itself."""
    try:
        return kind(value)
    except ValueError as exc:
        raise error(f"Invalid {kind.__name__}: {value!r}") from exc
