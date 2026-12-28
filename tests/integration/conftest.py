from __future__ import annotations

import os
from collections.abc import Generator
from typing import NoReturn

import psycopg
import pytest
from sqlalchemy import Engine, event, func, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session, sessionmaker

from money_console.bootstrap import resolve_alembic_script_location
from money_console.config.settings import load_settings
from money_console.infrastructure.database import (
    apply_migrations,
    create_engine_from_url,
    create_session_factory,
)
from money_console.infrastructure.models import Base


def _database_unavailable(reason: str) -> NoReturn:
    """Skip locally, but fail in CI so a missing database never looks green."""
    if os.environ.get("CI"):
        pytest.fail(reason)
    pytest.skip(reason)


def _do_not_wait_for_the_disk(connection: psycopg.Connection, _record: object) -> None:
    """Only a power cut could lose something, and nobody keeps the data of a test."""
    connection.execute("SET synchronous_commit = off")
    connection.commit()


@pytest.fixture(scope="session")
def integration_engine() -> Generator[Engine, None, None]:
    settings = load_settings()
    url = (settings.test_database_url or "").strip()
    if not url:
        _database_unavailable(
            "MONEY_CONSOLE_TEST_DATABASE_URL is not configured for integration tests."
        )

    parsed = make_url(url)
    db_name = parsed.database or ""
    if not db_name.endswith("_test"):
        pytest.fail(f"Integration tests require a database ending in '_test', got '{db_name}'.")

    engine = create_engine_from_url(url)
    event.listen(engine, "connect", _do_not_wait_for_the_disk)
    try:
        with engine.connect() as conn:
            current_db = conn.execute(text("SELECT current_database()")).scalar_one()
            if not str(current_db).endswith("_test"):
                pytest.fail(
                    f"Connected database '{current_db}' does not end with '_test'. Aborting."
                )
    except pytest.fail.Exception:
        engine.dispose()
        raise
    except Exception as exc:
        engine.dispose()
        _database_unavailable(f"PostgreSQL test database not reachable: {exc}")

    apply_migrations(url, script_location=resolve_alembic_script_location())
    try:
        yield engine
    finally:
        engine.dispose()


def _empty(engine: Engine) -> None:
    """Delete every row and start the ids again.

    With the few rows of a test, this takes a small part of what TRUNCATE needs.
    """
    with engine.begin() as connection:
        current_db = connection.scalar(text("SELECT current_database()"))
        assert str(current_db).endswith("_test")
        for table in reversed(Base.metadata.sorted_tables):
            connection.execute(table.delete())
            if "id" in table.columns:
                sequence = func.pg_get_serial_sequence(table.name, "id")
                connection.execute(select(func.setval(sequence, 1, False)))


@pytest.fixture
def session_factory(integration_engine: Engine) -> Generator[sessionmaker[Session], None, None]:
    """Session factory over an empty test database."""
    _empty(integration_engine)
    yield create_session_factory(integration_engine)
    _empty(integration_engine)


@pytest.fixture
def db_session(session_factory: sessionmaker[Session]) -> Generator[Session, None, None]:
    with session_factory() as session:
        yield session
