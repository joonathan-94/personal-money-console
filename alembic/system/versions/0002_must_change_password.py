"""temporary passwords that must be changed

Revision ID: system_0002_must_change
Revises: system_0001_users
Create Date: 2026-12-28

"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "system_0002_must_change"
down_revision: str | Sequence[str] | None = "system_0001_users"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "users",
        sa.Column("must_change_password", sa.Boolean, nullable=False, server_default=sa.false()),
        schema="app_system",
    )


def downgrade() -> None:
    op.drop_column("users", "must_change_password", schema="app_system")
