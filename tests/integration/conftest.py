from __future__ import annotations

from collections.abc import Generator

import pytest
from sqlalchemy import Engine, create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session, sessionmaker

from money_console.bootstrap import resolve_alembic_script_location
from money_console.config.settings import load_settings
from money_console.infrastructure.database import apply_migrations


@pytest.fixture(scope="session")
def integration_engine() -> Generator[Engine, None, None]:
    settings = load_settings()
    url = (settings.test_database_url or "").strip()
    if not url:
        pytest.skip("MONEY_CONSOLE_TEST_DATABASE_URL is not configured for integration tests.")

    parsed = make_url(url)
    db_name = parsed.database or ""
    if not db_name.endswith("_test"):
        pytest.fail(f"Integration tests require a database ending in '_test', got '{db_name}'.")

    engine = create_engine(url, pool_pre_ping=True)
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
        pytest.skip(f"PostgreSQL test database not reachable: {exc}")

    apply_migrations(url, script_location=resolve_alembic_script_location())
    try:
        yield engine
    finally:
        engine.dispose()


@pytest.fixture
def db_session(integration_engine: Engine) -> Generator[Session, None, None]:
    session_maker = sessionmaker(
        bind=integration_engine,
        autoflush=False,
        expire_on_commit=False,
    )
    session = session_maker()
    try:
        current_db = session.execute(text("SELECT current_database()")).scalar_one()
        assert str(current_db).endswith("_test")
        session.execute(
            text(
                "TRUNCATE accounts, categories, tags, exchange_rates, "
                "transfers, movements, movement_tags, audit_events "
                "RESTART IDENTITY CASCADE"
            )
        )
        session.commit()
        yield session
    finally:
        session.rollback()
        session.execute(
            text(
                "TRUNCATE accounts, categories, tags, exchange_rates, "
                "transfers, movements, movement_tags, audit_events "
                "RESTART IDENTITY CASCADE"
            )
        )
        session.commit()
        session.close()
