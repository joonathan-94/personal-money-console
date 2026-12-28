from __future__ import annotations

import pytest
from sqlalchemy import Engine, text

from money_console.bootstrap import resolve_alembic_script_location
from money_console.infrastructure.database import check_database_diagnostics

pytestmark = pytest.mark.integration


def _diagnose(engine: Engine):
    return check_database_diagnostics(engine, script_location=resolve_alembic_script_location())


def test_a_database_from_a_newer_version_is_not_migrated(integration_engine: Engine) -> None:
    current = _diagnose(integration_engine)
    assert current.available and not current.pending_migrations

    def set_revision(revision: str) -> None:
        with integration_engine.begin() as connection:
            assert str(connection.scalar(text("SELECT current_database()"))).endswith("_test")
            connection.execute(text("UPDATE alembic_version SET version_num = :r"), {"r": revision})

    try:
        set_revision("9999_future")
        newer = _diagnose(integration_engine)
        set_revision("0001_initial_schema")
        older = _diagnose(integration_engine)
    finally:
        set_revision(current.alembic_current)
    assert not newer.available and not newer.pending_migrations
    assert "versión más nueva" in newer.message
    assert older.available and older.pending_migrations
