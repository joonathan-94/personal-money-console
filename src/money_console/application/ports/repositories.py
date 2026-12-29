from __future__ import annotations

from collections.abc import Collection, Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from typing import Any, NamedTuple, Protocol
from uuid import UUID

from money_console.domain.account import Account
from money_console.domain.budget import Budget
from money_console.domain.category import Category
from money_console.domain.enums import (
    AuditAction,
    CurrencyUnit,
    KakeiboGroup,
    MovementDirection,
    MovementKind,
)
from money_console.domain.exchange_rate import ExchangeRate
from money_console.domain.habits import PastMovement
from money_console.domain.kakeibo_review import KakeiboReview
from money_console.domain.money import Money
from money_console.domain.monthly_plan import MonthlyPlan
from money_console.domain.movement import Movement
from money_console.domain.period import Period
from money_console.domain.recurring import RecurringItem, ResolvedDate
from money_console.domain.savings_goal import GoalAllocation, SavingsGoal
from money_console.domain.tag import Tag
from money_console.domain.transfer import Transfer


@dataclass(frozen=True, slots=True)
class MovementFilter:
    """Combinable movement search criteria; unset fields do not filter."""

    account_id: int | None = None
    kind: MovementKind | None = None
    direction: MovementDirection | None = None
    category_id: int | None = None
    kakeibo_group: KakeiboGroup | None = None
    start_date: date | None = None
    end_date: date | None = None
    search_text: str | None = None
    min_amount: Decimal | None = None
    max_amount: Decimal | None = None
    include_deleted: bool = False


@dataclass(frozen=True, slots=True)
class ReportFilter:
    """Dates of a report, both included, and the optional filters that narrow it."""

    start_date: date
    end_date: date
    account_id: int | None = None
    kakeibo_group: KakeiboGroup | None = None
    category_id: int | None = None

    @property
    def is_expense_only(self) -> bool:
        return self.kakeibo_group is not None or self.category_id is not None


@dataclass(frozen=True, slots=True, kw_only=True)
class DatedAmount:
    """Money that can be converted with the rate of its date, or with the recorded one."""

    amount: Money
    occurred_on: date
    exchange_rate_id: int | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class MovementTotal(DatedAmount):
    """Movements of a day that share kind, category, currency and recorded rate."""

    kind: MovementKind
    category_id: int | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class PaidExpense(DatedAmount):
    """An expense registered by confirming a date of something that repeats."""

    name: str


class MovementRow(NamedTuple):
    """A stored movement without the cost of an entity, to go through all of them."""

    id: int
    uuid: UUID
    account_id: int
    kind: MovementKind
    direction: MovementDirection
    amount: Decimal
    currency: CurrencyUnit
    occurred_on: date
    description: str | None
    category_id: int | None
    installments: int | None
    is_deleted: bool


class CardMovement(NamedTuple):
    """What a statement needs to know of a movement of a credit card."""

    account_id: int
    kind: MovementKind
    direction: MovementDirection
    amount: Decimal
    occurred_on: date
    description: str | None
    installments: int | None


@dataclass(frozen=True, slots=True)
class ActivityFilter:
    """Which events of the history to read. Empty fields do not filter."""

    entity_types: tuple[str, ...] = ()
    actions: tuple[AuditAction, ...] = ()
    entity_id: int | None = None
    since: datetime | None = None
    search_text: str = ""


@dataclass(frozen=True, slots=True)
class FieldChange:
    """What a field said before and after an event. It is the same if it did not change."""

    field: str
    before: str | None
    after: str | None
    is_private: bool = False  # It changed, but what it said is not kept.

    @property
    def is_change(self) -> bool:
        return self.is_private or self.before != self.after


@dataclass(frozen=True, slots=True)
class ActivityRecord:
    """Something that happened to a record, with everything that the record said."""

    id: int
    occurred_at: datetime
    entity_type: str
    entity_id: int | None
    action: AuditAction
    fields: tuple[FieldChange, ...] = ()
    is_from_now: bool = False
    """The oldest events did not keep every value: the missing ones are those it has now."""

    @property
    def changes(self) -> tuple[FieldChange, ...]:
        return tuple(field for field in self.fields if field.is_change)


class ActivityRepositoryPort(Protocol):
    def search(
        self, criteria: ActivityFilter, *, limit: int, offset: int = 0
    ) -> Sequence[ActivityRecord]:
        """Return the events, the newest first."""
        ...

    def count_by_action(self, criteria: ActivityFilter) -> Mapping[AuditAction, int]:
        """Count the events of each action, whatever the actions that the filter asks for."""
        ...


class AccountRepositoryPort(Protocol):
    def save(self, account: Account, *, audit_action: AuditAction | None = None) -> Account: ...

    def get_by_id(self, account_id: int) -> Account | None: ...

    def list_all(self, *, active_only: bool = False) -> Sequence[Account]: ...


class CategoryRepositoryPort(Protocol):
    def save(self, category: Category, *, audit_action: AuditAction | None = None) -> Category: ...

    def get_by_id(self, category_id: int) -> Category | None: ...

    def get_by_name(self, name: str) -> Category | None: ...

    def list_all(self, *, active_only: bool = False) -> Sequence[Category]: ...


class TagRepositoryPort(Protocol):
    def save(self, tag: Tag, *, audit_action: AuditAction | None = None) -> Tag: ...

    def get_by_id(self, tag_id: int) -> Tag | None: ...

    def get_by_name(self, name: str) -> Tag | None: ...

    def list_all(self, *, active_only: bool = False) -> Sequence[Tag]: ...


class ExchangeRateRepositoryPort(Protocol):
    def save(self, rate: ExchangeRate) -> ExchangeRate: ...

    def get_by_id(self, rate_id: int) -> ExchangeRate | None: ...

    def get_effective_rate(
        self, rate_type: CurrencyUnit, target_date: date
    ) -> ExchangeRate | None: ...

    def get_many(self, rate_ids: Collection[int]) -> Mapping[int, ExchangeRate]: ...

    def get_effective_rates(
        self, rate_type: CurrencyUnit, target_dates: Collection[date]
    ) -> Mapping[date, ExchangeRate]:
        """Return get_effective_rate() for many dates, without those that have no rate."""
        ...

    def list_all(
        self, *, rate_type: CurrencyUnit | None = None, limit: int | None = None
    ) -> Sequence[ExchangeRate]:
        """Return the rates, the latest first."""
        ...


class MovementRepositoryPort(Protocol):
    def save(
        self,
        movement: Movement,
        *,
        tag_ids: Collection[int] | None = None,
        audit_action: AuditAction | None = None,
    ) -> Movement:
        """Store a movement with these tags; if none are given, it keeps the ones it has."""
        ...

    def add_many(
        self, entries: Sequence[tuple[Movement, Collection[int]]], *, audit_action: AuditAction
    ) -> None:
        """Store new movements with their tags, as save() would one by one."""
        ...

    def get_by_id(self, movement_id: int) -> Movement | None: ...

    def search(
        self,
        criteria: MovementFilter,
        *,
        limit: int | None = None,
        offset: int = 0,
        total: int | None = None,
    ) -> Sequence[Movement]:
        """Return a page, the newest first; knowing the total makes the last ones faster."""
        ...

    def count(self, criteria: MovementFilter) -> int: ...

    def list_past(
        self,
        criteria: MovementFilter,
        *,
        limit: int | None = None,
        described: bool = False,
        excluded_id: int | None = None,
    ) -> Sequence[PastMovement]:
        """Return what matters of the movements to compare others with them, the newest first.

        It leaves out the fees of the transfers and, if `described`, the ones that do not
        have a description.
        """
        ...

    def iter_rows(self, *, include_deleted: bool = False) -> Iterator[MovementRow]:
        """Yield every movement, the oldest first, without holding all of them."""
        ...

    def list_by_transfer(self, transfer_id: int) -> Sequence[Movement]:
        """Return the legs and every fee of a transfer, including deleted ones."""
        ...

    def exists_for_account(self, account_id: int) -> bool:
        """Tell whether the account has any movement, including deleted ones."""
        ...

    def net_totals_by_account(self) -> Mapping[int, Decimal]:
        """Return inflows minus outflows per account, ignoring deleted movements."""
        ...

    def list_for_cards(self, since: Mapping[int, date]) -> Sequence[CardMovement]:
        """Return the movements of each account since a day, the oldest first.

        They include the older purchases that may still have an installment to come.
        """
        ...

    def period_totals(
        self,
        start_date: date,
        end_date: date,
        *,
        account_id: int | None = None,
        category_id: int | None = None,
        kakeibo_group: KakeiboGroup | None = None,
        by_month: CurrencyUnit | None = None,
    ) -> Sequence[MovementTotal]:
        """Add up real income and expenses between the dates, both included.

        Income has no category, so filtering by category or group leaves only expenses.
        The movements in the `by_month` currency come added by month, with its first day.
        """
        ...

    def tag_ids_by_movement(
        self, movement_ids: Collection[int] | None = None
    ) -> Mapping[int, frozenset[int]]:
        """Return the tags of the movements that have any; by default, of all of them."""
        ...


class TransferRepositoryPort(Protocol):
    def save(self, transfer: Transfer, *, audit_action: AuditAction | None = None) -> Transfer: ...

    def get_by_id(self, transfer_id: int) -> Transfer | None: ...

    def get_many(self, transfer_ids: Collection[int]) -> Mapping[int, Transfer]: ...


class BudgetRepositoryPort(Protocol):
    def save(self, budget: Budget, *, audit_action: AuditAction | None = None) -> Budget: ...

    def delete(self, budget: Budget) -> None: ...

    def get_by_id(self, budget_id: int) -> Budget | None: ...

    def list_by_period(self, period: Period) -> Sequence[Budget]: ...


class SavingsGoalRepositoryPort(Protocol):
    def save(
        self, goal: SavingsGoal, *, audit_action: AuditAction | None = None
    ) -> SavingsGoal: ...

    def get_by_id(self, goal_id: int) -> SavingsGoal | None: ...

    def list_all(self) -> Sequence[SavingsGoal]: ...

    def exists_for_account(self, account_id: int) -> bool: ...

    def save_allocation(self, allocation: GoalAllocation) -> GoalAllocation: ...

    def get_allocation(self, allocation_id: int) -> GoalAllocation | None: ...

    def list_allocations(
        self,
        goal_ids: Collection[int] | None = None,
        *,
        start_date: date | None = None,
        end_date: date | None = None,
        include_deleted: bool = False,
    ) -> Sequence[GoalAllocation]:
        """Return the allocations of some goals, by default of all, between the dates."""
        ...

    def list_allocations_by_movement(self, movement_id: int) -> Sequence[GoalAllocation]:
        """Return every allocation of a movement, including deleted ones."""
        ...

    def allocated_by_movement(self, movement_ids: Collection[int]) -> Mapping[int, Decimal]:
        """Return how much of each movement is allocated to goals."""
        ...


class KakeiboReviewRepositoryPort(Protocol):
    def save(self, review: KakeiboReview) -> KakeiboReview: ...

    def delete(self, review: KakeiboReview) -> None: ...

    def get_by_period(self, period: Period) -> KakeiboReview | None: ...

    def list_all(self) -> Sequence[KakeiboReview]:
        """Return the reviews from the newest period to the oldest."""
        ...


class ResolvedRecord(NamedTuple):
    """An answered date with the money it registered, if any."""

    resolved: ResolvedDate
    amount: Money | None
    is_deleted: bool


class RecurringRepositoryPort(Protocol):
    def save(
        self, item: RecurringItem, *, audit_action: AuditAction | None = None
    ) -> RecurringItem: ...

    def delete(self, item: RecurringItem) -> None:
        """Delete the item and its answers, never the movements they registered."""
        ...

    def get_by_id(self, item_id: int) -> RecurringItem | None: ...

    def list_all(self, *, active_only: bool = False) -> Sequence[RecurringItem]: ...

    def exists_for_account(self, account_id: int) -> bool: ...

    def resolve(self, resolved: ResolvedDate) -> ResolvedDate:
        """Store the answer to a date. The database rejects a second one for the same date."""
        ...

    def reopen(self, resolved: ResolvedDate) -> None:
        """Forget the answer to a date."""
        ...

    def resolved_dates(
        self, item_ids: Collection[int], since: date
    ) -> Mapping[int, Collection[date]]:
        """Return the answered dates of each item since a day."""
        ...

    def paid_expenses(self, start_date: date, end_date: date) -> Sequence[PaidExpense]:
        """Return the expenses in force between two days that came from a recurring item."""
        ...

    def list_records(self, item_id: int) -> Sequence[ResolvedRecord]:
        """Return the answered dates of an item, from the newest."""
        ...


class MonthlyPlanRepositoryPort(Protocol):
    def save(self, plan: MonthlyPlan) -> MonthlyPlan: ...

    def delete(self, plan: MonthlyPlan) -> None: ...

    def find(self, periods: Collection[Period]) -> Mapping[Period, MonthlyPlan]:
        """Return the plans of those months, leaving out the months without one."""
        ...

    def get_last_before(self, period: Period) -> MonthlyPlan | None: ...


type BackupTables = Mapping[str, Sequence[Mapping[str, Any]]]


class BackupRepositoryPort(Protocol):
    """Access to all the data at once, as JSON values that refer to each other by UUID."""

    def freeze(self) -> None:
        """Read from now on the data as it is at this moment, without stopping anyone."""
        ...

    def lock(self) -> None:
        """Keep others from reading or writing until the transaction ends."""
        ...

    def last_change(self) -> str | None:
        """Identify the last change of the data, or None when there is no data."""
        ...

    def export_rows(self) -> Iterator[tuple[str, Iterable[str]]]:
        """Yield each table with its rows as JSON; use them before asking for the next one."""
        ...

    def parse(self, tables: BackupTables) -> BackupTables:
        """Convert the values, or raise ImportValidationError if any is wrong or missing."""
        ...

    def replace_all(self, tables: BackupTables) -> None:
        """Delete everything and store what parse() returned."""
        ...
