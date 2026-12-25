"""keep the actual amount of closed budgets

Revision ID: 0002_closed_budget_amount
Revises: 0001_initial_schema
Create Date: 2026-12-24

"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0002_closed_budget_amount"
down_revision: str | Sequence[str] | None = "0001_initial_schema"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "budgets",
        sa.Column("closed_actual_amount", sa.Numeric(precision=18, scale=4), nullable=True),
    )
    op.create_check_constraint(
        op.f("ck_budgets_closed_actual"),
        "budgets",
        "(status = 'CLOSED') = (closed_actual_amount IS NOT NULL)",
    )


def downgrade() -> None:
    op.drop_constraint(op.f("ck_budgets_closed_actual"), "budgets", type_="check")
    op.drop_column("budgets", "closed_actual_amount")
