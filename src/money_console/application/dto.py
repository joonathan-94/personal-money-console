"""Immutable data returned by use cases, safe to hand over between threads."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal

from money_console.application.ports import ReportFilter
from money_console.domain.account import Account
from money_console.domain.category import Category
from money_console.domain.credit_card import CardStatus, CardTerms, Statement
from money_console.domain.enums import (
    AccountNature,
    AccountType,
    AllocationDirection,
    BudgetAlert,
    CurrencyUnit,
    Frequency,
    GoalStatus,
    KakeiboGroup,
    MovementDirection,
    MovementKind,
    RecurringKind,
    ResolutionStatus,
)
from money_console.domain.exchange_rate import ExchangeRate
from money_console.domain.kakeibo_review import KakeiboReview
from money_console.domain.money import Money
from money_console.domain.monthly_plan import SpendingGuide
from money_console.domain.period import Period
from money_console.domain.rate_snapshot import RateSnapshot
from money_console.domain.savings_goal import GoalAllocation
from money_console.domain.tag import Tag


@dataclass(frozen=True, slots=True)
class AccountDTO:
    id: int
    name: str
    account_type: AccountType
    nature: AccountNature
    currency: CurrencyUnit
    initial_balance: Money
    initial_balance_date: date
    balance: Money
    is_active: bool
    card: CardTerms | None = None
    card_status: CardStatus | None = None

    @classmethod
    def from_entity(
        cls, account: Account, net_total: Decimal, card_status: CardStatus | None = None
    ) -> AccountDTO:
        return cls(
            id=account.id,
            name=account.name,
            account_type=account.account_type,
            nature=account.nature,
            currency=account.currency,
            initial_balance=account.initial_balance,
            initial_balance_date=account.initial_balance_date,
            balance=account.initial_balance + Money(net_total, account.currency),
            is_active=account.is_active,
            card=account.card,
            card_status=card_status,
        )


@dataclass(frozen=True, slots=True)
class AccountOptionDTO:
    """An account to choose from: it has no balance, which is costly to calculate."""

    id: int
    name: str
    account_type: AccountType
    nature: AccountNature
    currency: CurrencyUnit
    is_active: bool
    card: CardTerms | None = None

    @classmethod
    def from_entity(cls, account: Account) -> AccountOptionDTO:
        return cls(
            id=account.id,
            name=account.name,
            account_type=account.account_type,
            nature=account.nature,
            currency=account.currency,
            is_active=account.is_active,
            card=account.card,
        )


@dataclass(frozen=True, slots=True)
class CategoryDTO:
    id: int
    name: str
    kakeibo_group: KakeiboGroup
    is_active: bool

    @classmethod
    def from_entity(cls, category: Category) -> CategoryDTO:
        return cls(category.id, category.name, category.kakeibo_group, category.is_active)


@dataclass(frozen=True, slots=True)
class TagDTO:
    id: int
    name: str
    is_active: bool

    @classmethod
    def from_entity(cls, tag: Tag) -> TagDTO:
        return cls(tag.id, tag.name, tag.is_active)


@dataclass(frozen=True, slots=True)
class CatalogDTO:
    """What a movement can refer to, including what is inactive."""

    accounts: tuple[AccountOptionDTO, ...]
    categories: tuple[CategoryDTO, ...]
    tags: tuple[TagDTO, ...]


@dataclass(frozen=True, slots=True)
class ExchangeRateDTO:
    id: int
    rate_type: CurrencyUnit
    value_clp: Decimal
    effective_date: date
    fetched_at: datetime
    source: str
    is_manual: bool

    @classmethod
    def from_entity(cls, rate: ExchangeRate) -> ExchangeRateDTO:
        return cls(
            id=rate.id,
            rate_type=rate.rate_type,
            value_clp=rate.value_clp,
            effective_date=rate.effective_date,
            fetched_at=rate.fetched_at,
            source=rate.source,
            is_manual=rate.is_manual,
        )


@dataclass(frozen=True, slots=True)
class ConversionDTO:
    original: Money
    converted: Money
    rate: RateSnapshot


@dataclass(frozen=True, slots=True)
class MovementDTO:
    id: int
    account_id: int
    account_name: str
    kind: MovementKind
    direction: MovementDirection
    amount: Money
    occurred_on: date
    description: str | None
    category_id: int | None
    category_name: str | None
    kakeibo_group: KakeiboGroup | None
    tags: tuple[TagDTO, ...]
    exchange_rate_id: int | None
    is_deleted: bool
    transfer_id: int | None = None
    is_transfer_fee: bool = False
    counterpart_account_name: str | None = None
    installments: int | None = None


@dataclass(frozen=True, slots=True)
class TransferDTO:
    id: int
    from_account_id: int
    from_account_name: str
    to_account_id: int
    to_account_name: str
    source_amount: Money
    destination_amount: Money
    occurred_on: date
    description: str | None
    rate: RateSnapshot | None
    is_received_calculated: bool
    fee_amount: Money | None
    fee_category_id: int | None
    is_deleted: bool


@dataclass(frozen=True, slots=True)
class TransferQuote:
    received: Money
    rate: RateSnapshot | None


@dataclass(frozen=True, slots=True)
class MovementPage:
    items: tuple[MovementDTO, ...]
    total: int
    catalog: CatalogDTO


@dataclass(frozen=True, slots=True)
class BudgetDTO:
    """`unconverted` holds the expenses left out of `actual` because a rate is missing."""

    id: int
    period: Period
    kakeibo_group: KakeiboGroup | None
    category_id: int | None
    category_name: str | None
    planned: Money
    actual: Money
    remaining: Money
    percent: Decimal
    alert: BudgetAlert
    unconverted: tuple[Money, ...]
    is_closed: bool


@dataclass(frozen=True, slots=True)
class BudgetPeriodDTO:
    period: Period
    budgets: tuple[BudgetDTO, ...]
    is_closed: bool
    has_ended: bool


@dataclass(frozen=True, slots=True)
class AllocationDTO:
    id: int
    direction: AllocationDirection
    amount: Money
    occurred_on: date
    movement_id: int | None
    note: str | None

    @classmethod
    def from_entity(cls, allocation: GoalAllocation) -> AllocationDTO:
        return cls(
            id=allocation.id,
            direction=allocation.direction,
            amount=allocation.amount,
            occurred_on=allocation.occurred_on,
            movement_id=allocation.movement_id,
            note=allocation.note,
        )


@dataclass(frozen=True, slots=True)
class GoalDTO:
    """`lacks_funds` warns that its account holds less than its open goals have saved."""

    id: int
    name: str
    target: Money
    target_date: date | None
    account_id: int | None
    account_name: str | None
    status: GoalStatus
    is_open: bool
    saved: Money
    remaining: Money
    percent: Decimal
    allocations: tuple[AllocationDTO, ...]
    lacks_funds: bool


@dataclass(frozen=True, slots=True)
class LinkableMovementDTO:
    id: int
    kind: MovementKind
    occurred_on: date
    description: str | None
    amount: Money
    available: Money


@dataclass(frozen=True, slots=True)
class ReviewDTO:
    id: int
    period: Period
    reviewed_on: date
    summary: str
    what_worked: str
    what_to_improve: str
    savings_reflection: str

    @classmethod
    def from_entity(cls, review: KakeiboReview) -> ReviewDTO:
        return cls(
            id=review.id,
            period=review.period,
            reviewed_on=review.reviewed_on,
            summary=review.summary,
            what_worked=review.what_worked,
            what_to_improve=review.what_to_improve,
            savings_reflection=review.savings_reflection,
        )


@dataclass(frozen=True, slots=True)
class PeriodSummaryDTO:
    """Figures of a month in one currency.

    `goal_savings` is contributions minus withdrawals. Amounts in the currencies listed in
    `missing_rates` are partly or completely left out.
    """

    period: Period
    income: Money
    expense: Money
    net: Money
    expense_by_group: Mapping[KakeiboGroup, Money]
    goal_savings: Money
    budget_count: int
    exceeded_budgets: int
    missing_rates: frozenset[CurrencyUnit]


@dataclass(frozen=True, slots=True)
class ReviewPeriodDTO:
    period: Period
    review: ReviewDTO | None
    current: PeriodSummaryDTO
    previous: PeriodSummaryDTO
    planned_savings: Money | None
    """In the currency of the plan of the month, or None without a plan."""


@dataclass(frozen=True, slots=True)
class MonthTotalDTO:
    period: Period
    income: Money
    expense: Money
    net: Money


@dataclass(frozen=True, slots=True)
class OverviewDTO:
    """Current situation in one currency. `debts` is negative or zero."""

    accounts: tuple[AccountDTO, ...]
    total: Money
    assets: Money
    debts: Money
    months: tuple[MonthTotalDTO, ...]
    missing_rates: frozenset[CurrencyUnit]


@dataclass(frozen=True, slots=True)
class GroupTotalDTO:
    kakeibo_group: KakeiboGroup
    amount: Money
    percent: Decimal


@dataclass(frozen=True, slots=True)
class CategoryTotalDTO:
    id: int
    name: str
    kakeibo_group: KakeiboGroup
    amount: Money
    percent: Decimal


@dataclass(frozen=True, slots=True)
class GoalTotalDTO:
    id: int
    name: str
    target: Money
    saved: Money
    percent: Decimal


@dataclass(frozen=True, slots=True)
class ReportDTO:
    """A report with everything needed to reproduce it: filters, currency and rates.

    `unconverted` holds, per currency, the amounts left out because a rate is missing.
    """

    criteria: ReportFilter
    account_name: str | None
    category_name: str | None
    currency: CurrencyUnit
    generated_at: datetime
    income: Money
    expense: Money
    net: Money
    months: tuple[MonthTotalDTO, ...]
    groups: tuple[GroupTotalDTO, ...]
    categories: tuple[CategoryTotalDTO, ...]
    goals: tuple[GoalTotalDTO, ...]
    rates: tuple[RateSnapshot, ...]
    unconverted: tuple[Money, ...]


@dataclass(frozen=True, slots=True)
class InsightsDTO:
    """What the current month says so far."""

    previous_income: Money
    """Of the previous month up to the same day, so both periods compare fairly."""
    previous_expense: Money
    daily_expense: Money
    savings_rate: Decimal | None
    """Percent of the income not spent, or None while there is no income."""
    groups: tuple[GroupTotalDTO, ...]
    categories: tuple[CategoryTotalDTO, ...]


@dataclass(frozen=True, slots=True)
class RecurringDTO:
    """`next_on` is the first date without an answer, or None when it has finished."""

    id: int
    name: str
    kind: RecurringKind
    amount: Money
    account_id: int
    account_name: str
    to_account_id: int | None
    to_account_name: str | None
    category_id: int | None
    category_name: str | None
    frequency: Frequency
    next_on: date | None
    ends_on: date | None
    is_active: bool


@dataclass(frozen=True, slots=True)
class UpcomingDTO:
    """A date that waits for the user: that of a recurring item or the payment of a card."""

    item_id: int | None
    name: str
    kind: RecurringKind
    amount: Money
    due_on: date
    days_left: int
    account_name: str
    to_account_name: str | None
    category_name: str | None
    to_account_id: int | None = None
    card_id: int | None = None

    @property
    def id(self) -> tuple[int | None, int | None, date]:
        return self.item_id, self.card_id, self.due_on

    @property
    def is_late(self) -> bool:
        return self.days_left < 0


@dataclass(frozen=True, slots=True)
class StatementLineDTO:
    """What a statement asks for a purchase; a payment is negative.

    The debt that the card had at the beginning has no kind.
    """

    occurred_on: date
    kind: MovementKind | None
    description: str | None
    amount: Money
    installment: int
    installments: int


@dataclass(frozen=True, slots=True)
class StatementDTO:
    """`previous_balance` is unknown for a statement that has not started."""

    statement: Statement
    is_closed: bool
    previous_balance: Money | None
    lines: tuple[StatementLineDTO, ...]
    total: Money
    has_previous: bool
    has_next: bool


@dataclass(frozen=True, slots=True)
class RecurringPageDTO:
    items: tuple[RecurringDTO, ...]
    upcoming: tuple[UpcomingDTO, ...]


@dataclass(frozen=True, slots=True)
class RecurringRecordDTO:
    """An answered date. `is_deleted` tells that what it registered is in the trash."""

    id: int
    due_on: date
    status: ResolutionStatus
    amount: Money | None
    is_deleted: bool

    @property
    def can_reopen(self) -> bool:
        return self.is_deleted or self.status is ResolutionStatus.SKIPPED


@dataclass(frozen=True, slots=True)
class PlanProgressDTO:
    """The plan of a month and how it goes, in the currency of the plan.

    `available` is what the income leaves after the savings and the fixed expenses, paid or
    not. `spent` are the other expenses and `remaining` the difference.
    """

    period: Period
    expected_income: Money
    savings_target: Money
    fixed: Money
    available: Money
    spent: Money
    remaining: Money
    guide: SpendingGuide | None
    """What can be spent now. Only the current month has one."""
    missing_rates: frozenset[CurrencyUnit]


@dataclass(frozen=True, slots=True)
class PlanSuggestionDTO:
    currency: CurrencyUnit
    expected_income: Money | None
    savings_target: Money | None


@dataclass(frozen=True, slots=True)
class FixedExpenseDTO:
    """`day` is when it was paid or, while it waits, when it is due."""

    name: str
    day: date
    amount: Money
    is_paid: bool

    @property
    def id(self) -> tuple[str, date, bool]:
        return self.name, self.day, self.is_paid


@dataclass(frozen=True, slots=True)
class ProjectionDTO:
    """Estimate of what the month will cost, or None while it is too early to tell."""

    expense: Money | None
    average: Money | None


@dataclass(frozen=True, slots=True)
class CushionDTO:
    """How long the money would last at the average expense of the last complete `months`."""

    funds: Money
    months: int
    monthly_essential: Money
    monthly_expense: Money
    essential_months: Decimal | None
    total_months: Decimal | None
    missing_rates: frozenset[CurrencyUnit]


@dataclass(frozen=True, slots=True)
class PlanPageDTO:
    """`suggestion` is there without a plan, and `projection` only in the current month."""

    period: Period
    currency: CurrencyUnit
    plan: PlanProgressDTO | None
    suggestion: PlanSuggestionDTO | None
    fixed: tuple[FixedExpenseDTO, ...]
    fixed_total: Money
    projection: ProjectionDTO | None
    cushion: CushionDTO
    missing_rates: frozenset[CurrencyUnit]


@dataclass(frozen=True, slots=True)
class DashboardDTO:
    overview: OverviewDTO
    budgets: tuple[BudgetDTO, ...]
    goals: tuple[GoalDTO, ...]
    insights: InsightsDTO
    upcoming: tuple[UpcomingDTO, ...]
    plan: PlanProgressDTO | None
    lacks_plan: bool
    """The previous month had a plan and this one does not have it yet."""
