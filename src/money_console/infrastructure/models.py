from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Identity,
    Index,
    MetaData,
    Numeric,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

NAMING_CONVENTION = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING_CONVENTION)


class Account(Base):
    __tablename__ = "accounts"
    __table_args__ = (
        UniqueConstraint("uuid"),
        CheckConstraint("btrim(name) <> ''", name="name_not_blank"),
        CheckConstraint(
            "account_type IN ('CHECKING', 'CASH', 'SAVINGS', 'CREDIT', 'OTHER')",
            name="account_type",
        ),
        CheckConstraint("nature IN ('ASSET', 'LIABILITY')", name="nature"),
        CheckConstraint("currency IN ('CLP', 'USD', 'UF')", name="currency"),
        CheckConstraint(
            "(account_type = 'CREDIT' AND nature = 'LIABILITY') "
            "OR (account_type IN ('CHECKING', 'CASH', 'SAVINGS') "
            "AND nature = 'ASSET') "
            "OR (account_type = 'OTHER')",
            name="type_nature",
        ),
        CheckConstraint(
            "(currency = 'CLP' AND initial_balance = round(initial_balance, 0)) "
            "OR (currency = 'USD' AND initial_balance = round(initial_balance, 2)) "
            "OR (currency = 'UF' AND initial_balance = round(initial_balance, 4))",
            name="balance_precision",
        ),
        CheckConstraint(
            "(closing_day IS NULL AND due_day IS NULL AND credit_limit IS NULL "
            "AND minimum_percent IS NULL) "
            "OR (account_type = 'CREDIT' AND closing_day IS NOT NULL AND due_day IS NOT NULL "
            "AND closing_day BETWEEN 1 AND 31 AND due_day BETWEEN 1 AND 31)",
            name="card_days",
        ),
        CheckConstraint(
            "credit_limit > 0 AND credit_limit = round(credit_limit, "
            "CASE currency WHEN 'CLP' THEN 0 WHEN 'USD' THEN 2 ELSE 4 END)",
            name="credit_limit",
        ),
        CheckConstraint(
            "minimum_percent > 0 AND minimum_percent <= 100",
            name="minimum_percent",
        ),
        Index("ix_accounts_is_active", "is_active", postgresql_where=text("is_active")),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=False), primary_key=True)
    uuid: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True), nullable=False, server_default=text("gen_random_uuid()")
    )
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    account_type: Mapped[str] = mapped_column(String(20), nullable=False)
    nature: Mapped[str] = mapped_column(String(10), nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    initial_balance: Mapped[Decimal] = mapped_column(
        Numeric(18, 4), nullable=False, server_default=text("0")
    )
    initial_balance_date: Mapped[date] = mapped_column(Date, nullable=False)
    closing_day: Mapped[int | None] = mapped_column(SmallInteger)
    due_day: Mapped[int | None] = mapped_column(SmallInteger)
    credit_limit: Mapped[Decimal | None] = mapped_column(Numeric(18, 4))
    minimum_percent: Mapped[Decimal | None] = mapped_column(Numeric(5, 2))
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class Category(Base):
    __tablename__ = "categories"
    __table_args__ = (
        UniqueConstraint("uuid"),
        CheckConstraint("btrim(name) <> ''", name="name_not_blank"),
        CheckConstraint(
            "kakeibo_group IN ('SURVIVAL', 'OPTIONAL', 'CULTURE', 'EXTRA')",
            name="kakeibo_group",
        ),
        Index("uq_categories_name_lower", text("lower(name)"), unique=True),
        Index("ix_categories_group_active", "kakeibo_group", "is_active"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=False), primary_key=True)
    uuid: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True), nullable=False, server_default=text("gen_random_uuid()")
    )
    name: Mapped[str] = mapped_column(String(80), nullable=False)
    kakeibo_group: Mapped[str] = mapped_column(String(10), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class Tag(Base):
    __tablename__ = "tags"
    __table_args__ = (
        UniqueConstraint("uuid"),
        CheckConstraint("btrim(name) <> ''", name="name_not_blank"),
        Index("uq_tags_name_lower", text("lower(name)"), unique=True),
        Index("ix_tags_is_active", "is_active", postgresql_where=text("is_active")),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=False), primary_key=True)
    uuid: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True), nullable=False, server_default=text("gen_random_uuid()")
    )
    name: Mapped[str] = mapped_column(String(60), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class ExchangeRate(Base):
    __tablename__ = "exchange_rates"
    __table_args__ = (
        UniqueConstraint("uuid"),
        CheckConstraint("rate_type IN ('UF', 'USD')", name="rate_type"),
        CheckConstraint("value_clp > 0", name="value_positive"),
        CheckConstraint("btrim(source) <> ''", name="source_not_blank"),
        Index(
            "ix_exchange_rates_type_effective",
            "rate_type",
            text("effective_date DESC"),
            text("fetched_at DESC"),
            text("id DESC"),
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=False), primary_key=True)
    uuid: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True), nullable=False, server_default=text("gen_random_uuid()")
    )
    rate_type: Mapped[str] = mapped_column(String(3), nullable=False)
    value_clp: Mapped[Decimal] = mapped_column(Numeric(18, 6), nullable=False)
    effective_date: Mapped[date] = mapped_column(Date, nullable=False)
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    source: Mapped[str] = mapped_column(String(120), nullable=False)
    is_manual: Mapped[bool] = mapped_column(Boolean, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class Transfer(Base):
    __tablename__ = "transfers"
    __table_args__ = (
        UniqueConstraint("uuid"),
        CheckConstraint("from_account_id <> to_account_id", name="accounts_distinct"),
        CheckConstraint("source_amount > 0 AND destination_amount > 0", name="amounts_positive"),
        CheckConstraint("source_currency IN ('CLP', 'USD', 'UF')", name="source_currency"),
        CheckConstraint(
            "destination_currency IN ('CLP', 'USD', 'UF')",
            name="destination_currency",
        ),
        CheckConstraint(
            "(source_currency = destination_currency "
            "AND source_amount = destination_amount "
            "AND exchange_rate_id IS NULL) "
            "OR (source_currency <> destination_currency "
            "AND exchange_rate_id IS NOT NULL)",
            name="currency_amounts",
        ),
        CheckConstraint(
            "(source_currency = 'CLP' AND source_amount = round(source_amount, 0)) "
            "OR (source_currency = 'USD' AND source_amount = round(source_amount, 2)) "
            "OR (source_currency = 'UF' AND source_amount = round(source_amount, 4))",
            name="source_precision",
        ),
        CheckConstraint(
            "(destination_currency = 'CLP' "
            "AND destination_amount = round(destination_amount, 0)) "
            "OR (destination_currency = 'USD' "
            "AND destination_amount = round(destination_amount, 2)) "
            "OR (destination_currency = 'UF' "
            "AND destination_amount = round(destination_amount, 4))",
            name="destination_precision",
        ),
        Index(
            "ix_transfers_from_occurred",
            "from_account_id",
            "occurred_on",
            postgresql_where=text("deleted_at IS NULL"),
        ),
        Index(
            "ix_transfers_to_occurred",
            "to_account_id",
            "occurred_on",
            postgresql_where=text("deleted_at IS NULL"),
        ),
        Index(
            "ix_transfers_occurred",
            "occurred_on",
            postgresql_where=text("deleted_at IS NULL"),
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=False), primary_key=True)
    uuid: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True), nullable=False, server_default=text("gen_random_uuid()")
    )
    from_account_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("accounts.id"), nullable=False
    )
    to_account_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("accounts.id"), nullable=False
    )
    occurred_on: Mapped[date] = mapped_column(Date, nullable=False)
    source_amount: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    source_currency: Mapped[str] = mapped_column(String(3), nullable=False)
    destination_amount: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    destination_currency: Mapped[str] = mapped_column(String(3), nullable=False)
    exchange_rate_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("exchange_rates.id"), nullable=True
    )
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class Movement(Base):
    __tablename__ = "movements"
    __table_args__ = (
        UniqueConstraint("uuid"),
        CheckConstraint("amount > 0", name="amount_positive"),
        CheckConstraint(
            "kind IN ('INCOME', 'EXPENSE', 'ADJUSTMENT', 'TRANSFER_OUT', 'TRANSFER_IN')",
            name="kind",
        ),
        CheckConstraint("direction IN ('INFLOW', 'OUTFLOW')", name="direction"),
        CheckConstraint("currency IN ('CLP', 'USD', 'UF')", name="currency"),
        CheckConstraint(
            "(kind IN ('EXPENSE', 'TRANSFER_OUT') AND direction = 'OUTFLOW') "
            "OR (kind IN ('INCOME', 'TRANSFER_IN') AND direction = 'INFLOW') "
            "OR (kind = 'ADJUSTMENT' AND direction IN ('INFLOW', 'OUTFLOW'))",
            name="kind_direction",
        ),
        CheckConstraint(
            "(kind = 'EXPENSE' AND category_id IS NOT NULL) "
            "OR (kind <> 'EXPENSE' AND category_id IS NULL)",
            name="expense_category",
        ),
        CheckConstraint(
            "(kind IN ('TRANSFER_OUT', 'TRANSFER_IN') AND transfer_id IS NOT NULL) "
            "OR (kind NOT IN ('TRANSFER_OUT', 'TRANSFER_IN') AND transfer_id IS NULL)",
            name="transfer_link",
        ),
        CheckConstraint(
            "linked_transfer_id IS NULL OR kind = 'EXPENSE'",
            name="linked_transfer",
        ),
        CheckConstraint(
            "(currency = 'CLP' AND amount = round(amount, 0)) "
            "OR (currency = 'USD' AND amount = round(amount, 2)) "
            "OR (currency = 'UF' AND amount = round(amount, 4))",
            name="precision",
        ),
        CheckConstraint(
            "installments IS NULL OR (kind = 'EXPENSE' AND installments BETWEEN 2 AND 48)",
            name="installments",
        ),
        Index(
            "uq_movements_transfer_out",
            "transfer_id",
            unique=True,
            postgresql_where=text("kind = 'TRANSFER_OUT'"),
        ),
        Index(
            "uq_movements_transfer_in",
            "transfer_id",
            unique=True,
            postgresql_where=text("kind = 'TRANSFER_IN'"),
        ),
        Index(
            "uq_movements_fee_per_transfer",
            "linked_transfer_id",
            unique=True,
            postgresql_where=text(
                "kind = 'EXPENSE' AND linked_transfer_id IS NOT NULL AND deleted_at IS NULL"
            ),
        ),
        Index(
            "ix_movements_account_occurred",
            "account_id",
            "occurred_on",
            postgresql_where=text("deleted_at IS NULL"),
        ),
        Index(
            "ix_movements_occurred",
            "occurred_on",
            postgresql_where=text("deleted_at IS NULL"),
        ),
        Index(
            "ix_movements_category_occurred",
            "category_id",
            "occurred_on",
            postgresql_where=text("deleted_at IS NULL AND category_id IS NOT NULL"),
        ),
        Index(
            "ix_movements_kind_occurred",
            "kind",
            "occurred_on",
            postgresql_where=text("deleted_at IS NULL"),
        ),
        Index(
            "ix_movements_linked_transfer",
            "linked_transfer_id",
            postgresql_where=text("linked_transfer_id IS NOT NULL"),
        ),
        Index(
            "ix_movements_installments",
            "account_id",
            "occurred_on",
            postgresql_where=text("installments IS NOT NULL AND deleted_at IS NULL"),
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=False), primary_key=True)
    uuid: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True), nullable=False, server_default=text("gen_random_uuid()")
    )
    account_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("accounts.id"), nullable=False)
    kind: Mapped[str] = mapped_column(String(20), nullable=False)
    direction: Mapped[str] = mapped_column(String(10), nullable=False)
    amount: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    occurred_on: Mapped[date] = mapped_column(Date, nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    category_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("categories.id"), nullable=True
    )
    transfer_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("transfers.id"), nullable=True
    )
    linked_transfer_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("transfers.id"), nullable=True
    )
    exchange_rate_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("exchange_rates.id"), nullable=True
    )
    installments: Mapped[int | None] = mapped_column(SmallInteger)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class MovementTag(Base):
    __tablename__ = "movement_tags"
    __table_args__ = (Index("ix_movement_tags_tag_id", "tag_id"),)

    movement_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("movements.id"), primary_key=True
    )
    tag_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("tags.id"), primary_key=True)


class Budget(Base):
    __tablename__ = "budgets"
    __table_args__ = (
        UniqueConstraint("uuid"),
        CheckConstraint(r"period ~ '^[0-9]{4}-(0[1-9]|1[0-2])$'", name="period_format"),
        CheckConstraint("scope_type IN ('GROUP', 'CATEGORY')", name="scope_type"),
        CheckConstraint(
            "kakeibo_group IS NULL OR "
            "kakeibo_group IN ('SURVIVAL', 'OPTIONAL', 'CULTURE', 'EXTRA')",
            name="kakeibo_group",
        ),
        CheckConstraint("currency IN ('CLP', 'USD', 'UF')", name="currency"),
        CheckConstraint("status IN ('OPEN', 'CLOSED')", name="status"),
        CheckConstraint("planned_amount > 0", name="planned_positive"),
        CheckConstraint(
            "(scope_type = 'GROUP' AND kakeibo_group IS NOT NULL "
            "AND category_id IS NULL) "
            "OR (scope_type = 'CATEGORY' AND category_id IS NOT NULL "
            "AND kakeibo_group IS NULL)",
            name="scope_exclusive",
        ),
        CheckConstraint(
            "(currency = 'CLP' AND planned_amount = round(planned_amount, 0)) "
            "OR (currency = 'USD' AND planned_amount = round(planned_amount, 2)) "
            "OR (currency = 'UF' AND planned_amount = round(planned_amount, 4))",
            name="precision",
        ),
        CheckConstraint(
            "(status = 'CLOSED') = (closed_actual_amount IS NOT NULL)", name="closed_actual"
        ),
        Index(
            "uq_budgets_group_period",
            "period",
            "kakeibo_group",
            unique=True,
            postgresql_where=text("scope_type = 'GROUP'"),
        ),
        Index(
            "uq_budgets_category_period",
            "period",
            "category_id",
            unique=True,
            postgresql_where=text("scope_type = 'CATEGORY'"),
        ),
        Index("ix_budgets_period_status", "period", "status"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=False), primary_key=True)
    uuid: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True), nullable=False, server_default=text("gen_random_uuid()")
    )
    period: Mapped[str] = mapped_column(String(7), nullable=False)
    scope_type: Mapped[str] = mapped_column(String(10), nullable=False)
    kakeibo_group: Mapped[str | None] = mapped_column(String(10), nullable=True)
    category_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("categories.id"), nullable=True
    )
    planned_amount: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False, server_default=text("'CLP'"))
    status: Mapped[str] = mapped_column(String(10), nullable=False, server_default=text("'OPEN'"))
    closed_actual_amount: Mapped[Decimal | None] = mapped_column(Numeric(18, 4), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class SavingsGoal(Base):
    __tablename__ = "savings_goals"
    __table_args__ = (
        UniqueConstraint("uuid"),
        CheckConstraint("btrim(name) <> ''", name="name_not_blank"),
        CheckConstraint("currency IN ('CLP', 'USD', 'UF')", name="currency"),
        CheckConstraint(
            "status IN ('ACTIVE', 'ACHIEVED', 'ARCHIVED', 'CLOSED')",
            name="status",
        ),
        CheckConstraint("target_amount > 0", name="target_positive"),
        CheckConstraint(
            "(currency = 'CLP' AND target_amount = round(target_amount, 0)) "
            "OR (currency = 'USD' AND target_amount = round(target_amount, 2)) "
            "OR (currency = 'UF' AND target_amount = round(target_amount, 4))",
            name="precision",
        ),
        Index(
            "ix_savings_goals_account",
            "account_id",
            postgresql_where=text("account_id IS NOT NULL"),
        ),
        Index("ix_savings_goals_status", "status"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=False), primary_key=True)
    uuid: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True), nullable=False, server_default=text("gen_random_uuid()")
    )
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    target_amount: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    target_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    account_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("accounts.id"), nullable=True
    )
    status: Mapped[str] = mapped_column(String(10), nullable=False, server_default=text("'ACTIVE'"))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class GoalAllocation(Base):
    __tablename__ = "goal_allocations"
    __table_args__ = (
        UniqueConstraint("uuid"),
        CheckConstraint("amount > 0", name="amount_positive"),
        CheckConstraint(
            "direction IN ('CONTRIBUTION', 'WITHDRAWAL')",
            name="direction",
        ),
        Index(
            "ix_goal_allocations_goal_occurred",
            "goal_id",
            "occurred_on",
            postgresql_where=text("deleted_at IS NULL"),
        ),
        Index(
            "ix_goal_allocations_movement",
            "movement_id",
            postgresql_where=text("movement_id IS NOT NULL"),
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=False), primary_key=True)
    uuid: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True), nullable=False, server_default=text("gen_random_uuid()")
    )
    goal_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("savings_goals.id"), nullable=False)
    movement_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("movements.id"), nullable=True
    )
    direction: Mapped[str] = mapped_column(String(12), nullable=False)
    amount: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    occurred_on: Mapped[date] = mapped_column(Date, nullable=False)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class RecurringItem(Base):
    """Something that repeats; its dates are calculated, never stored in advance."""

    __tablename__ = "recurring_items"
    __table_args__ = (
        UniqueConstraint("uuid"),
        CheckConstraint("btrim(name) <> ''", name="name_not_blank"),
        CheckConstraint("kind IN ('INCOME', 'EXPENSE', 'TRANSFER')", name="kind"),
        CheckConstraint("frequency IN ('WEEKLY', 'MONTHLY', 'YEARLY')", name="frequency"),
        CheckConstraint("currency IN ('CLP', 'USD', 'UF')", name="currency"),
        CheckConstraint("amount > 0", name="amount_positive"),
        CheckConstraint(
            "(currency = 'CLP' AND amount = round(amount, 0)) "
            "OR (currency = 'USD' AND amount = round(amount, 2)) "
            "OR (currency = 'UF' AND amount = round(amount, 4))",
            name="precision",
        ),
        CheckConstraint("(kind = 'EXPENSE') = (category_id IS NOT NULL)", name="expense_category"),
        CheckConstraint(
            "(kind = 'TRANSFER') = (to_account_id IS NOT NULL)", name="transfer_account"
        ),
        CheckConstraint("to_account_id <> account_id", name="accounts_distinct"),
        CheckConstraint("ends_on >= starts_on", name="dates"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=False), primary_key=True)
    uuid: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True), nullable=False, server_default=text("gen_random_uuid()")
    )
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    kind: Mapped[str] = mapped_column(String(8), nullable=False)
    account_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("accounts.id"), nullable=False)
    to_account_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("accounts.id"), nullable=True
    )
    category_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("categories.id"), nullable=True
    )
    amount: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    frequency: Mapped[str] = mapped_column(String(8), nullable=False)
    starts_on: Mapped[date] = mapped_column(Date, nullable=False)
    ends_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    resumed_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class RecurringDate(Base):
    """A date that was confirmed or skipped. Being unique, it cannot be registered twice."""

    __tablename__ = "recurring_dates"
    __table_args__ = (
        UniqueConstraint("uuid"),
        UniqueConstraint("item_id", "due_on"),
        CheckConstraint("status IN ('CONFIRMED', 'SKIPPED')", name="status"),
        CheckConstraint(
            "num_nonnulls(movement_id, transfer_id) = "
            "CASE status WHEN 'CONFIRMED' THEN 1 ELSE 0 END",
            name="record",
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=False), primary_key=True)
    uuid: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True), nullable=False, server_default=text("gen_random_uuid()")
    )
    item_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("recurring_items.id", ondelete="CASCADE"), nullable=False
    )
    due_on: Mapped[date] = mapped_column(Date, nullable=False)
    status: Mapped[str] = mapped_column(String(9), nullable=False)
    movement_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("movements.id"), nullable=True
    )
    transfer_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("transfers.id"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class KakeiboReview(Base):
    __tablename__ = "kakeibo_reviews"
    __table_args__ = (
        UniqueConstraint("uuid"),
        UniqueConstraint("period"),
        CheckConstraint(r"period ~ '^[0-9]{4}-(0[1-9]|1[0-2])$'", name="period_format"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=False), primary_key=True)
    uuid: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True), nullable=False, server_default=text("gen_random_uuid()")
    )
    period: Mapped[str] = mapped_column(String(7), nullable=False)
    reviewed_on: Mapped[date] = mapped_column(Date, nullable=False)
    summary: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("''"))
    what_worked: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("''"))
    what_to_improve: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("''"))
    savings_reflection: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("''"))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class MonthlyPlan(Base):
    __tablename__ = "monthly_plans"
    __table_args__ = (
        UniqueConstraint("uuid"),
        UniqueConstraint("period"),
        CheckConstraint(r"period ~ '^[0-9]{4}-(0[1-9]|1[0-2])$'", name="period_format"),
        CheckConstraint("currency IN ('CLP', 'USD', 'UF')", name="currency"),
        CheckConstraint(
            "expected_income > 0 AND savings_target BETWEEN 0 AND expected_income",
            name="amounts",
        ),
        CheckConstraint(
            "(currency = 'CLP' AND expected_income = round(expected_income, 0) "
            "AND savings_target = round(savings_target, 0)) "
            "OR (currency = 'USD' AND expected_income = round(expected_income, 2) "
            "AND savings_target = round(savings_target, 2)) "
            "OR (currency = 'UF' AND expected_income = round(expected_income, 4) "
            "AND savings_target = round(savings_target, 4))",
            name="precision",
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=False), primary_key=True)
    uuid: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True), nullable=False, server_default=text("gen_random_uuid()")
    )
    period: Mapped[str] = mapped_column(String(7), nullable=False)
    expected_income: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    savings_target: Mapped[Decimal] = mapped_column(Numeric(18, 4), nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class AuditEvent(Base):
    __tablename__ = "audit_events"
    __table_args__ = (
        CheckConstraint("entity_id IS NOT NULL OR entity_uuid IS NOT NULL", name="reference"),
        Index(
            "ix_audit_events_entity",
            "entity_type",
            "entity_id",
            text("occurred_at DESC"),
        ),
        Index("ix_audit_events_occurred", text("occurred_at DESC")),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=False), primary_key=True)
    entity_type: Mapped[str] = mapped_column(String(60), nullable=False)
    entity_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    entity_uuid: Mapped[UUID | None] = mapped_column(PGUUID(as_uuid=True), nullable=True)
    action: Mapped[str] = mapped_column(String(30), nullable=False)
    occurred_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    summary: Mapped[str] = mapped_column(Text, nullable=False)
    changes: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
