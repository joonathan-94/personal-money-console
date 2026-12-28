"""add the plan of each month

Revision ID: 0004_monthly_plans
Revises: 0003_recurring_items
Create Date: 2026-12-28

"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0004_monthly_plans"
down_revision: str | Sequence[str] | None = "0003_recurring_items"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _amount(name: str) -> sa.Column:
    return sa.Column(name, sa.Numeric(precision=18, scale=4), nullable=False)


def _moment(name: str) -> sa.Column:
    return sa.Column(
        name, sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
    )


def upgrade() -> None:
    op.create_table(
        "monthly_plans",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column("uuid", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("period", sa.String(length=7), nullable=False),
        _amount("expected_income"),
        _amount("savings_target"),
        sa.Column("currency", sa.String(length=3), nullable=False),
        _moment("created_at"),
        _moment("updated_at"),
        sa.CheckConstraint(
            "period ~ '^[0-9]{4}-(0[1-9]|1[0-2])$'", name=op.f("ck_monthly_plans_period_format")
        ),
        sa.CheckConstraint(
            "currency IN ('CLP', 'USD', 'UF')", name=op.f("ck_monthly_plans_currency")
        ),
        sa.CheckConstraint(
            "expected_income > 0 AND savings_target BETWEEN 0 AND expected_income",
            name=op.f("ck_monthly_plans_amounts"),
        ),
        sa.CheckConstraint(
            "(currency = 'CLP' AND expected_income = round(expected_income, 0) "
            "AND savings_target = round(savings_target, 0)) "
            "OR (currency = 'USD' AND expected_income = round(expected_income, 2) "
            "AND savings_target = round(savings_target, 2)) "
            "OR (currency = 'UF' AND expected_income = round(expected_income, 4) "
            "AND savings_target = round(savings_target, 4))",
            name=op.f("ck_monthly_plans_precision"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_monthly_plans")),
        sa.UniqueConstraint("period", name=op.f("uq_monthly_plans_period")),
        sa.UniqueConstraint("uuid", name=op.f("uq_monthly_plans_uuid")),
    )


def downgrade() -> None:
    op.drop_table("monthly_plans")
