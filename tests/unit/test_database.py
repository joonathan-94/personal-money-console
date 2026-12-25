from __future__ import annotations

import pytest

from money_console.infrastructure.database import (
    DatabaseUnavailableError,
    apply_migrations,
    create_engine_from_url,
    create_session_factory,
    validate_database_url,
)
from money_console.infrastructure.unit_of_work import SqlAlchemyUnitOfWork


def test_validate_database_url_accepts_psycopg() -> None:
    url = "postgresql+psycopg://money_console:pass@localhost:5432/money_console_dev"
    assert validate_database_url(url) == url


def test_validate_database_url_rejects_other_backends() -> None:
    with pytest.raises(DatabaseUnavailableError):
        validate_database_url("sqlite:///local.db")
    with pytest.raises(DatabaseUnavailableError):
        validate_database_url("postgresql://user:pass@localhost:5432/db")


def test_validate_database_url_rejects_invalid_url() -> None:
    with pytest.raises(DatabaseUnavailableError):
        validate_database_url("not-a-valid-url")


def test_apply_migrations_accepts_url_encoded_password(monkeypatch, tmp_path) -> None:
    received: list[str | None] = []
    monkeypatch.setattr(
        "money_console.infrastructure.database.command.upgrade",
        lambda config, _revision: received.append(config.get_main_option("sqlalchemy.url")),
    )
    url = "postgresql+psycopg://user:p%40ss@localhost:5432/db"
    apply_migrations(url, script_location=tmp_path)
    assert received == [url]


def test_lost_connection_becomes_an_application_error() -> None:
    engine = create_engine_from_url("postgresql+psycopg://u:p@localhost:1/db")
    factory = create_session_factory(engine)
    with pytest.raises(DatabaseUnavailableError), SqlAlchemyUnitOfWork(factory) as uow:
        uow.accounts.list_all()
    engine.dispose()
