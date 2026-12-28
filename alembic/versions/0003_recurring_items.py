"""add recurring items and the dates already answered

Revision ID: 0003_recurring_items
Revises: 0002_closed_budget_amount
Create Date: 2026-12-28

"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0003_recurring_items"
down_revision: str | Sequence[str] | None = "0002_closed_budget_amount"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _identity() -> list[sa.Column]:
    return [
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column("uuid", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
    ]


def _moment(name: str) -> sa.Column:
    return sa.Column(
        name, sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
    )


def upgrade() -> None:
    op.create_table(
        "recurring_items",
        *_identity(),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("kind", sa.String(length=8), nullable=False),
        sa.Column("account_id", sa.BigInteger(), nullable=False),
        sa.Column("to_account_id", sa.BigInteger(), nullable=True),
        sa.Column("category_id", sa.BigInteger(), nullable=True),
        sa.Column("amount", sa.Numeric(precision=18, scale=4), nullable=False),
        sa.Column("currency", sa.String(length=3), nullable=False),
        sa.Column("frequency", sa.String(length=8), nullable=False),
        sa.Column("starts_on", sa.Date(), nullable=False),
        sa.Column("ends_on", sa.Date(), nullable=True),
        sa.Column("resumed_on", sa.Date(), nullable=True),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        _moment("created_at"),
        _moment("updated_at"),
        sa.CheckConstraint("btrim(name) <> ''", name=op.f("ck_recurring_items_name_not_blank")),
        sa.CheckConstraint(
            "kind IN ('INCOME', 'EXPENSE', 'TRANSFER')", name=op.f("ck_recurring_items_kind")
        ),
        sa.CheckConstraint(
            "frequency IN ('WEEKLY', 'MONTHLY', 'YEARLY')",
            name=op.f("ck_recurring_items_frequency"),
        ),
        sa.CheckConstraint(
            "currency IN ('CLP', 'USD', 'UF')", name=op.f("ck_recurring_items_currency")
        ),
        sa.CheckConstraint("amount > 0", name=op.f("ck_recurring_items_amount_positive")),
        sa.CheckConstraint(
            "(currency = 'CLP' AND amount = round(amount, 0)) "
            "OR (currency = 'USD' AND amount = round(amount, 2)) "
            "OR (currency = 'UF' AND amount = round(amount, 4))",
            name=op.f("ck_recurring_items_precision"),
        ),
        sa.CheckConstraint(
            "(kind = 'EXPENSE') = (category_id IS NOT NULL)",
            name=op.f("ck_recurring_items_expense_category"),
        ),
        sa.CheckConstraint(
            "(kind = 'TRANSFER') = (to_account_id IS NOT NULL)",
            name=op.f("ck_recurring_items_transfer_account"),
        ),
        sa.CheckConstraint(
            "to_account_id <> account_id", name=op.f("ck_recurring_items_accounts_distinct")
        ),
        sa.CheckConstraint("ends_on >= starts_on", name=op.f("ck_recurring_items_dates")),
        sa.ForeignKeyConstraint(
            ["account_id"], ["accounts.id"], name=op.f("fk_recurring_items_account_id_accounts")
        ),
        sa.ForeignKeyConstraint(
            ["to_account_id"],
            ["accounts.id"],
            name=op.f("fk_recurring_items_to_account_id_accounts"),
        ),
        sa.ForeignKeyConstraint(
            ["category_id"],
            ["categories.id"],
            name=op.f("fk_recurring_items_category_id_categories"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_recurring_items")),
        sa.UniqueConstraint("uuid", name=op.f("uq_recurring_items_uuid")),
    )
    op.create_table(
        "recurring_dates",
        *_identity(),
        sa.Column("item_id", sa.BigInteger(), nullable=False),
        sa.Column("due_on", sa.Date(), nullable=False),
        sa.Column("status", sa.String(length=9), nullable=False),
        sa.Column("movement_id", sa.BigInteger(), nullable=True),
        sa.Column("transfer_id", sa.BigInteger(), nullable=True),
        _moment("created_at"),
        sa.CheckConstraint(
            "status IN ('CONFIRMED', 'SKIPPED')", name=op.f("ck_recurring_dates_status")
        ),
        sa.CheckConstraint(
            "num_nonnulls(movement_id, transfer_id) = "
            "CASE status WHEN 'CONFIRMED' THEN 1 ELSE 0 END",
            name=op.f("ck_recurring_dates_record"),
        ),
        sa.ForeignKeyConstraint(
            ["item_id"],
            ["recurring_items.id"],
            name=op.f("fk_recurring_dates_item_id_recurring_items"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["movement_id"], ["movements.id"], name=op.f("fk_recurring_dates_movement_id_movements")
        ),
        sa.ForeignKeyConstraint(
            ["transfer_id"], ["transfers.id"], name=op.f("fk_recurring_dates_transfer_id_transfers")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_recurring_dates")),
        sa.UniqueConstraint("item_id", "due_on", name=op.f("uq_recurring_dates_item_id")),
        sa.UniqueConstraint("uuid", name=op.f("uq_recurring_dates_uuid")),
    )


def downgrade() -> None:
    op.drop_table("recurring_dates")
    op.drop_table("recurring_items")
