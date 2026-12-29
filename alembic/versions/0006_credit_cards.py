"""add the billing cycle of the cards and the purchases in installments

Revision ID: 0006_credit_cards
Revises: 0005_activity_changes
Create Date: 2026-12-28

"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0006_credit_cards"
down_revision: str | Sequence[str] | None = "0005_activity_changes"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("accounts", sa.Column("closing_day", sa.SmallInteger(), nullable=True))
    op.add_column("accounts", sa.Column("due_day", sa.SmallInteger(), nullable=True))
    op.add_column(
        "accounts", sa.Column("credit_limit", sa.Numeric(precision=18, scale=4), nullable=True)
    )
    op.add_column(
        "accounts", sa.Column("minimum_percent", sa.Numeric(precision=5, scale=2), nullable=True)
    )
    op.create_check_constraint(
        op.f("ck_accounts_card_days"),
        "accounts",
        "(closing_day IS NULL AND due_day IS NULL AND credit_limit IS NULL "
        "AND minimum_percent IS NULL) "
        "OR (account_type = 'CREDIT' AND closing_day IS NOT NULL AND due_day IS NOT NULL "
        "AND closing_day BETWEEN 1 AND 31 AND due_day BETWEEN 1 AND 31)",
    )
    op.create_check_constraint(
        op.f("ck_accounts_credit_limit"),
        "accounts",
        "credit_limit > 0 AND credit_limit = round(credit_limit, "
        "CASE currency WHEN 'CLP' THEN 0 WHEN 'USD' THEN 2 ELSE 4 END)",
    )
    op.create_check_constraint(
        op.f("ck_accounts_minimum_percent"),
        "accounts",
        "minimum_percent > 0 AND minimum_percent <= 100",
    )
    op.add_column("movements", sa.Column("installments", sa.SmallInteger(), nullable=True))
    op.create_check_constraint(
        op.f("ck_movements_installments"),
        "movements",
        "installments IS NULL OR (kind = 'EXPENSE' AND installments BETWEEN 2 AND 48)",
    )
    op.create_index(
        "ix_movements_installments",
        "movements",
        ["account_id", "occurred_on"],
        postgresql_where=sa.text("installments IS NOT NULL AND deleted_at IS NULL"),
    )


def downgrade() -> None:
    op.drop_index("ix_movements_installments", table_name="movements")
    op.drop_column("movements", "installments")
    for name in ("minimum_percent", "credit_limit", "due_day", "closing_day"):
        op.drop_column("accounts", name)
