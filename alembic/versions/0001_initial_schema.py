"""initial schema

Revision ID: 0001_initial_schema
Revises:
Create Date: 2026-12-21

"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0001_initial_schema"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "accounts",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column(
            "uuid",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("account_type", sa.String(length=20), nullable=False),
        sa.Column("nature", sa.String(length=10), nullable=False),
        sa.Column("currency", sa.String(length=3), nullable=False),
        sa.Column(
            "initial_balance",
            sa.Numeric(precision=18, scale=4),
            server_default=sa.text("0"),
            nullable=False,
        ),
        sa.Column("initial_balance_date", sa.Date(), nullable=False),
        sa.Column(
            "is_active",
            sa.Boolean(),
            server_default=sa.text("true"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("btrim(name) <> ''", name="ck_accounts_name_not_blank"),
        sa.CheckConstraint(
            "account_type IN ('CHECKING', 'CASH', 'SAVINGS', 'CREDIT', 'OTHER')",
            name="ck_accounts_account_type",
        ),
        sa.CheckConstraint("nature IN ('ASSET', 'LIABILITY')", name="ck_accounts_nature"),
        sa.CheckConstraint("currency IN ('CLP', 'USD', 'UF')", name="ck_accounts_currency"),
        sa.CheckConstraint(
            "(account_type = 'CREDIT' AND nature = 'LIABILITY') "
            "OR (account_type IN ('CHECKING', 'CASH', 'SAVINGS') "
            "AND nature = 'ASSET') "
            "OR (account_type = 'OTHER')",
            name="ck_accounts_type_nature",
        ),
        sa.CheckConstraint(
            "(currency = 'CLP' AND initial_balance = round(initial_balance, 0)) "
            "OR (currency = 'USD' AND initial_balance = round(initial_balance, 2)) "
            "OR (currency = 'UF' AND initial_balance = round(initial_balance, 4))",
            name="ck_accounts_balance_precision",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_accounts"),
        sa.UniqueConstraint("uuid", name="uq_accounts_uuid"),
    )

    op.create_table(
        "categories",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column(
            "uuid",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("name", sa.String(length=80), nullable=False),
        sa.Column("kakeibo_group", sa.String(length=10), nullable=False),
        sa.Column(
            "is_active",
            sa.Boolean(),
            server_default=sa.text("true"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("btrim(name) <> ''", name="ck_categories_name_not_blank"),
        sa.CheckConstraint(
            "kakeibo_group IN ('SURVIVAL', 'OPTIONAL', 'CULTURE', 'EXTRA')",
            name="ck_categories_kakeibo_group",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_categories"),
        sa.UniqueConstraint("uuid", name="uq_categories_uuid"),
    )

    op.create_table(
        "tags",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column(
            "uuid",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("name", sa.String(length=60), nullable=False),
        sa.Column(
            "is_active",
            sa.Boolean(),
            server_default=sa.text("true"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("btrim(name) <> ''", name="ck_tags_name_not_blank"),
        sa.PrimaryKeyConstraint("id", name="pk_tags"),
        sa.UniqueConstraint("uuid", name="uq_tags_uuid"),
    )

    op.create_table(
        "exchange_rates",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column(
            "uuid",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("rate_type", sa.String(length=3), nullable=False),
        sa.Column("value_clp", sa.Numeric(precision=18, scale=6), nullable=False),
        sa.Column("effective_date", sa.Date(), nullable=False),
        sa.Column("fetched_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("source", sa.String(length=120), nullable=False),
        sa.Column("is_manual", sa.Boolean(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("rate_type IN ('UF', 'USD')", name="ck_exchange_rates_rate_type"),
        sa.CheckConstraint("value_clp > 0", name="ck_exchange_rates_value_positive"),
        sa.CheckConstraint("btrim(source) <> ''", name="ck_exchange_rates_source_not_blank"),
        sa.PrimaryKeyConstraint("id", name="pk_exchange_rates"),
        sa.UniqueConstraint("uuid", name="uq_exchange_rates_uuid"),
    )

    op.create_table(
        "transfers",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column(
            "uuid",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("from_account_id", sa.BigInteger(), nullable=False),
        sa.Column("to_account_id", sa.BigInteger(), nullable=False),
        sa.Column("occurred_on", sa.Date(), nullable=False),
        sa.Column("source_amount", sa.Numeric(precision=18, scale=4), nullable=False),
        sa.Column("source_currency", sa.String(length=3), nullable=False),
        sa.Column("destination_amount", sa.Numeric(precision=18, scale=4), nullable=False),
        sa.Column("destination_currency", sa.String(length=3), nullable=False),
        sa.Column("exchange_rate_id", sa.BigInteger(), nullable=True),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "from_account_id <> to_account_id", name="ck_transfers_accounts_distinct"
        ),
        sa.CheckConstraint(
            "source_amount > 0 AND destination_amount > 0",
            name="ck_transfers_amounts_positive",
        ),
        sa.CheckConstraint(
            "source_currency IN ('CLP', 'USD', 'UF')",
            name="ck_transfers_source_currency",
        ),
        sa.CheckConstraint(
            "destination_currency IN ('CLP', 'USD', 'UF')",
            name="ck_transfers_destination_currency",
        ),
        sa.CheckConstraint(
            "(source_currency = destination_currency "
            "AND source_amount = destination_amount "
            "AND exchange_rate_id IS NULL) "
            "OR (source_currency <> destination_currency "
            "AND exchange_rate_id IS NOT NULL)",
            name="ck_transfers_currency_amounts",
        ),
        sa.CheckConstraint(
            "(source_currency = 'CLP' AND source_amount = round(source_amount, 0)) "
            "OR (source_currency = 'USD' AND source_amount = round(source_amount, 2)) "
            "OR (source_currency = 'UF' AND source_amount = round(source_amount, 4))",
            name="ck_transfers_source_precision",
        ),
        sa.CheckConstraint(
            "(destination_currency = 'CLP' "
            "AND destination_amount = round(destination_amount, 0)) "
            "OR (destination_currency = 'USD' "
            "AND destination_amount = round(destination_amount, 2)) "
            "OR (destination_currency = 'UF' "
            "AND destination_amount = round(destination_amount, 4))",
            name="ck_transfers_destination_precision",
        ),
        sa.ForeignKeyConstraint(
            ["from_account_id"],
            ["accounts.id"],
            name="fk_transfers_from_account_id_accounts",
        ),
        sa.ForeignKeyConstraint(
            ["to_account_id"],
            ["accounts.id"],
            name="fk_transfers_to_account_id_accounts",
        ),
        sa.ForeignKeyConstraint(
            ["exchange_rate_id"],
            ["exchange_rates.id"],
            name="fk_transfers_exchange_rate_id_exchange_rates",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_transfers"),
        sa.UniqueConstraint("uuid", name="uq_transfers_uuid"),
    )

    op.create_table(
        "movements",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column(
            "uuid",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("account_id", sa.BigInteger(), nullable=False),
        sa.Column("kind", sa.String(length=20), nullable=False),
        sa.Column("direction", sa.String(length=10), nullable=False),
        sa.Column("amount", sa.Numeric(precision=18, scale=4), nullable=False),
        sa.Column("currency", sa.String(length=3), nullable=False),
        sa.Column("occurred_on", sa.Date(), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("category_id", sa.BigInteger(), nullable=True),
        sa.Column("transfer_id", sa.BigInteger(), nullable=True),
        sa.Column("linked_transfer_id", sa.BigInteger(), nullable=True),
        sa.Column("exchange_rate_id", sa.BigInteger(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("amount > 0", name="ck_movements_amount_positive"),
        sa.CheckConstraint(
            "kind IN ('INCOME', 'EXPENSE', 'ADJUSTMENT', 'TRANSFER_OUT', 'TRANSFER_IN')",
            name="ck_movements_kind",
        ),
        sa.CheckConstraint("direction IN ('INFLOW', 'OUTFLOW')", name="ck_movements_direction"),
        sa.CheckConstraint("currency IN ('CLP', 'USD', 'UF')", name="ck_movements_currency"),
        sa.CheckConstraint(
            "(kind IN ('EXPENSE', 'TRANSFER_OUT') AND direction = 'OUTFLOW') "
            "OR (kind IN ('INCOME', 'TRANSFER_IN') AND direction = 'INFLOW') "
            "OR (kind = 'ADJUSTMENT' AND direction IN ('INFLOW', 'OUTFLOW'))",
            name="ck_movements_kind_direction",
        ),
        sa.CheckConstraint(
            "(kind = 'EXPENSE' AND category_id IS NOT NULL) "
            "OR (kind <> 'EXPENSE' AND category_id IS NULL)",
            name="ck_movements_expense_category",
        ),
        sa.CheckConstraint(
            "(kind IN ('TRANSFER_OUT', 'TRANSFER_IN') AND transfer_id IS NOT NULL) "
            "OR (kind NOT IN ('TRANSFER_OUT', 'TRANSFER_IN') AND transfer_id IS NULL)",
            name="ck_movements_transfer_link",
        ),
        sa.CheckConstraint(
            "linked_transfer_id IS NULL OR kind = 'EXPENSE'",
            name="ck_movements_linked_transfer",
        ),
        sa.CheckConstraint(
            "(currency = 'CLP' AND amount = round(amount, 0)) "
            "OR (currency = 'USD' AND amount = round(amount, 2)) "
            "OR (currency = 'UF' AND amount = round(amount, 4))",
            name="ck_movements_precision",
        ),
        sa.ForeignKeyConstraint(
            ["account_id"], ["accounts.id"], name="fk_movements_account_id_accounts"
        ),
        sa.ForeignKeyConstraint(
            ["category_id"],
            ["categories.id"],
            name="fk_movements_category_id_categories",
        ),
        sa.ForeignKeyConstraint(
            ["transfer_id"], ["transfers.id"], name="fk_movements_transfer_id_transfers"
        ),
        sa.ForeignKeyConstraint(
            ["linked_transfer_id"],
            ["transfers.id"],
            name="fk_movements_linked_transfer_id_transfers",
        ),
        sa.ForeignKeyConstraint(
            ["exchange_rate_id"],
            ["exchange_rates.id"],
            name="fk_movements_exchange_rate_id_exchange_rates",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_movements"),
        sa.UniqueConstraint("uuid", name="uq_movements_uuid"),
    )

    op.create_table(
        "movement_tags",
        sa.Column("movement_id", sa.BigInteger(), nullable=False),
        sa.Column("tag_id", sa.BigInteger(), nullable=False),
        sa.ForeignKeyConstraint(
            ["movement_id"],
            ["movements.id"],
            name="fk_movement_tags_movement_id_movements",
        ),
        sa.ForeignKeyConstraint(["tag_id"], ["tags.id"], name="fk_movement_tags_tag_id_tags"),
        sa.PrimaryKeyConstraint("movement_id", "tag_id", name="pk_movement_tags"),
    )

    op.create_table(
        "budgets",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column(
            "uuid",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("period", sa.String(length=7), nullable=False),
        sa.Column("scope_type", sa.String(length=10), nullable=False),
        sa.Column("kakeibo_group", sa.String(length=10), nullable=True),
        sa.Column("category_id", sa.BigInteger(), nullable=True),
        sa.Column("planned_amount", sa.Numeric(precision=18, scale=4), nullable=False),
        sa.Column(
            "currency",
            sa.String(length=3),
            server_default=sa.text("'CLP'"),
            nullable=False,
        ),
        sa.Column(
            "status",
            sa.String(length=10),
            server_default=sa.text("'OPEN'"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            r"period ~ '^[0-9]{4}-(0[1-9]|1[0-2])$'", name="ck_budgets_period_format"
        ),
        sa.CheckConstraint("scope_type IN ('GROUP', 'CATEGORY')", name="ck_budgets_scope_type"),
        sa.CheckConstraint(
            "kakeibo_group IS NULL OR "
            "kakeibo_group IN ('SURVIVAL', 'OPTIONAL', 'CULTURE', 'EXTRA')",
            name="ck_budgets_kakeibo_group",
        ),
        sa.CheckConstraint("currency IN ('CLP', 'USD', 'UF')", name="ck_budgets_currency"),
        sa.CheckConstraint("status IN ('OPEN', 'CLOSED')", name="ck_budgets_status"),
        sa.CheckConstraint("planned_amount > 0", name="ck_budgets_planned_positive"),
        sa.CheckConstraint(
            "(scope_type = 'GROUP' AND kakeibo_group IS NOT NULL "
            "AND category_id IS NULL) "
            "OR (scope_type = 'CATEGORY' AND category_id IS NOT NULL "
            "AND kakeibo_group IS NULL)",
            name="ck_budgets_scope_exclusive",
        ),
        sa.CheckConstraint(
            "(currency = 'CLP' AND planned_amount = round(planned_amount, 0)) "
            "OR (currency = 'USD' AND planned_amount = round(planned_amount, 2)) "
            "OR (currency = 'UF' AND planned_amount = round(planned_amount, 4))",
            name="ck_budgets_precision",
        ),
        sa.ForeignKeyConstraint(
            ["category_id"],
            ["categories.id"],
            name="fk_budgets_category_id_categories",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_budgets"),
        sa.UniqueConstraint("uuid", name="uq_budgets_uuid"),
    )

    op.create_table(
        "savings_goals",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column(
            "uuid",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("target_amount", sa.Numeric(precision=18, scale=4), nullable=False),
        sa.Column("currency", sa.String(length=3), nullable=False),
        sa.Column("target_date", sa.Date(), nullable=True),
        sa.Column("account_id", sa.BigInteger(), nullable=True),
        sa.Column(
            "status",
            sa.String(length=10),
            server_default=sa.text("'ACTIVE'"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("btrim(name) <> ''", name="ck_savings_goals_name_not_blank"),
        sa.CheckConstraint("currency IN ('CLP', 'USD', 'UF')", name="ck_savings_goals_currency"),
        sa.CheckConstraint(
            "status IN ('ACTIVE', 'ACHIEVED', 'ARCHIVED', 'CLOSED')",
            name="ck_savings_goals_status",
        ),
        sa.CheckConstraint("target_amount > 0", name="ck_savings_goals_target_positive"),
        sa.CheckConstraint(
            "(currency = 'CLP' AND target_amount = round(target_amount, 0)) "
            "OR (currency = 'USD' AND target_amount = round(target_amount, 2)) "
            "OR (currency = 'UF' AND target_amount = round(target_amount, 4))",
            name="ck_savings_goals_precision",
        ),
        sa.ForeignKeyConstraint(
            ["account_id"],
            ["accounts.id"],
            name="fk_savings_goals_account_id_accounts",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_savings_goals"),
        sa.UniqueConstraint("uuid", name="uq_savings_goals_uuid"),
    )

    op.create_table(
        "goal_allocations",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column(
            "uuid",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("goal_id", sa.BigInteger(), nullable=False),
        sa.Column("movement_id", sa.BigInteger(), nullable=True),
        sa.Column("direction", sa.String(length=12), nullable=False),
        sa.Column("amount", sa.Numeric(precision=18, scale=4), nullable=False),
        sa.Column("occurred_on", sa.Date(), nullable=False),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("amount > 0", name="ck_goal_allocations_amount_positive"),
        sa.CheckConstraint(
            "direction IN ('CONTRIBUTION', 'WITHDRAWAL')",
            name="ck_goal_allocations_direction",
        ),
        sa.ForeignKeyConstraint(
            ["goal_id"],
            ["savings_goals.id"],
            name="fk_goal_allocations_goal_id_savings_goals",
        ),
        sa.ForeignKeyConstraint(
            ["movement_id"],
            ["movements.id"],
            name="fk_goal_allocations_movement_id_movements",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_goal_allocations"),
        sa.UniqueConstraint("uuid", name="uq_goal_allocations_uuid"),
    )

    op.create_table(
        "kakeibo_reviews",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column(
            "uuid",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("period", sa.String(length=7), nullable=False),
        sa.Column("reviewed_on", sa.Date(), nullable=False),
        sa.Column(
            "summary",
            sa.Text(),
            server_default=sa.text("''"),
            nullable=False,
        ),
        sa.Column(
            "what_worked",
            sa.Text(),
            server_default=sa.text("''"),
            nullable=False,
        ),
        sa.Column(
            "what_to_improve",
            sa.Text(),
            server_default=sa.text("''"),
            nullable=False,
        ),
        sa.Column(
            "savings_reflection",
            sa.Text(),
            server_default=sa.text("''"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            r"period ~ '^[0-9]{4}-(0[1-9]|1[0-2])$'",
            name="ck_kakeibo_reviews_period_format",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_kakeibo_reviews"),
        sa.UniqueConstraint("uuid", name="uq_kakeibo_reviews_uuid"),
        sa.UniqueConstraint("period", name="uq_kakeibo_reviews_period"),
    )

    op.create_table(
        "audit_events",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column("entity_type", sa.String(length=60), nullable=False),
        sa.Column("entity_id", sa.BigInteger(), nullable=True),
        sa.Column("entity_uuid", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("action", sa.String(length=30), nullable=False),
        sa.Column(
            "occurred_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("summary", sa.Text(), nullable=False),
        sa.CheckConstraint(
            "entity_id IS NOT NULL OR entity_uuid IS NOT NULL",
            name="ck_audit_events_reference",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_audit_events"),
    )

    op.create_index(
        "ix_accounts_is_active",
        "accounts",
        ["is_active"],
        postgresql_where=sa.text("is_active"),
    )
    op.create_index(
        "uq_categories_name_lower",
        "categories",
        [sa.text("lower(name)")],
        unique=True,
    )
    op.create_index(
        "ix_categories_group_active",
        "categories",
        ["kakeibo_group", "is_active"],
    )
    op.create_index(
        "uq_tags_name_lower",
        "tags",
        [sa.text("lower(name)")],
        unique=True,
    )
    op.create_index(
        "ix_tags_is_active",
        "tags",
        ["is_active"],
        postgresql_where=sa.text("is_active"),
    )
    op.create_index(
        "ix_exchange_rates_type_effective",
        "exchange_rates",
        [
            "rate_type",
            sa.text("effective_date DESC"),
            sa.text("fetched_at DESC"),
            sa.text("id DESC"),
        ],
    )
    op.create_index(
        "ix_transfers_from_occurred",
        "transfers",
        ["from_account_id", "occurred_on"],
        postgresql_where=sa.text("deleted_at IS NULL"),
    )
    op.create_index(
        "ix_transfers_to_occurred",
        "transfers",
        ["to_account_id", "occurred_on"],
        postgresql_where=sa.text("deleted_at IS NULL"),
    )
    op.create_index(
        "ix_transfers_occurred",
        "transfers",
        ["occurred_on"],
        postgresql_where=sa.text("deleted_at IS NULL"),
    )
    op.create_index(
        "uq_movements_transfer_out",
        "movements",
        ["transfer_id"],
        unique=True,
        postgresql_where=sa.text("kind = 'TRANSFER_OUT'"),
    )
    op.create_index(
        "uq_movements_transfer_in",
        "movements",
        ["transfer_id"],
        unique=True,
        postgresql_where=sa.text("kind = 'TRANSFER_IN'"),
    )
    op.create_index(
        "uq_movements_fee_per_transfer",
        "movements",
        ["linked_transfer_id"],
        unique=True,
        postgresql_where=sa.text(
            "kind = 'EXPENSE' AND linked_transfer_id IS NOT NULL AND deleted_at IS NULL"
        ),
    )
    op.create_index(
        "ix_movements_account_occurred",
        "movements",
        ["account_id", "occurred_on"],
        postgresql_where=sa.text("deleted_at IS NULL"),
    )
    op.create_index(
        "ix_movements_occurred",
        "movements",
        ["occurred_on"],
        postgresql_where=sa.text("deleted_at IS NULL"),
    )
    op.create_index(
        "ix_movements_category_occurred",
        "movements",
        ["category_id", "occurred_on"],
        postgresql_where=sa.text("deleted_at IS NULL AND category_id IS NOT NULL"),
    )
    op.create_index(
        "ix_movements_kind_occurred",
        "movements",
        ["kind", "occurred_on"],
        postgresql_where=sa.text("deleted_at IS NULL"),
    )
    op.create_index(
        "ix_movements_linked_transfer",
        "movements",
        ["linked_transfer_id"],
        postgresql_where=sa.text("linked_transfer_id IS NOT NULL"),
    )
    op.create_index(
        "ix_movement_tags_tag_id",
        "movement_tags",
        ["tag_id"],
    )
    op.create_index(
        "uq_budgets_group_period",
        "budgets",
        ["period", "kakeibo_group"],
        unique=True,
        postgresql_where=sa.text("scope_type = 'GROUP'"),
    )
    op.create_index(
        "uq_budgets_category_period",
        "budgets",
        ["period", "category_id"],
        unique=True,
        postgresql_where=sa.text("scope_type = 'CATEGORY'"),
    )
    op.create_index(
        "ix_budgets_period_status",
        "budgets",
        ["period", "status"],
    )
    op.create_index(
        "ix_savings_goals_account",
        "savings_goals",
        ["account_id"],
        postgresql_where=sa.text("account_id IS NOT NULL"),
    )
    op.create_index(
        "ix_savings_goals_status",
        "savings_goals",
        ["status"],
    )
    op.create_index(
        "ix_goal_allocations_goal_occurred",
        "goal_allocations",
        ["goal_id", "occurred_on"],
        postgresql_where=sa.text("deleted_at IS NULL"),
    )
    op.create_index(
        "ix_goal_allocations_movement",
        "goal_allocations",
        ["movement_id"],
        postgresql_where=sa.text("movement_id IS NOT NULL"),
    )
    op.create_index(
        "ix_audit_events_entity",
        "audit_events",
        ["entity_type", "entity_id", sa.text("occurred_at DESC")],
    )
    op.create_index(
        "ix_audit_events_occurred",
        "audit_events",
        [sa.text("occurred_at DESC")],
    )


def downgrade() -> None:
    op.drop_table("audit_events")
    op.drop_table("kakeibo_reviews")
    op.drop_table("goal_allocations")
    op.drop_table("savings_goals")
    op.drop_table("budgets")
    op.drop_table("movement_tags")
    op.drop_table("movements")
    op.drop_table("transfers")
    op.drop_table("exchange_rates")
    op.drop_table("tags")
    op.drop_table("categories")
    op.drop_table("accounts")
