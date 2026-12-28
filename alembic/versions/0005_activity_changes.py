"""keep what changed in each event

Revision ID: 0005_activity_changes
Revises: 0004_monthly_plans
Create Date: 2026-12-28

"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0005_activity_changes"
down_revision: str | Sequence[str] | None = "0004_monthly_plans"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("audit_events", sa.Column("changes", postgresql.JSONB(), nullable=True))


def downgrade() -> None:
    op.drop_column("audit_events", "changes")
