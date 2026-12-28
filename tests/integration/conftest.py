from __future__ import annotations

import os
from collections.abc import Generator
from typing import NoReturn

import pytest
from sqlalchemy import Engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session, sessionmaker

from money_console.bootstrap import resolve_alembic_script_location
from money_console.config.settings import load_settings
from money_console.infrastructure.database import (
    apply_migrations,
    create_engine_from_url,
    create_session_factory,
)


def _database_unavailable(reason: str) -> NoReturn:
    """Skip locally, but fail in CI so a missing database never looks green."""
    if os.environ.get("CI"):
        pytest.fail(reason)
    pytest.skip(reason)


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


def _truncate(session_factory: sessionmaker[Session]) -> None:
    with session_factory() as session:
        current_db = session.execute(text("SELECT current_database()")).scalar_one()
        assert str(current_db).endswith("_test")
        session.execute(
            text(
                "TRUNCATE accounts, categories, tags, exchange_rates, "
                "transfers, movements, movement_tags, budgets, savings_goals, "
                "goal_allocations, kakeibo_reviews, audit_events "
                "RESTART IDENTITY CASCADE"
            )
        )
        session.commit()


@pytest.fixture
def session_factory(integration_engine: Engine) -> Generator[sessionmaker[Session], None, None]:
    """Session factory over an empty test database."""
    factory = create_session_factory(integration_engine)
    _truncate(factory)
    yield factory
    _truncate(factory)


@pytest.fixture
def db_session(session_factory: sessionmaker[Session]) -> Generator[Session, None, None]:
    with session_factory() as session:
        yield session
