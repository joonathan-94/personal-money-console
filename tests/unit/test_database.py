from __future__ import annotations

import pytest

from money_console.infrastructure.database import (
    DatabaseUnavailableError,
    validate_database_url,
)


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
