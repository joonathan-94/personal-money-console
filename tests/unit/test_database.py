from __future__ import annotations

import socketserver
from threading import Thread

import pytest

from money_console.infrastructure.database import (
    DatabaseUnavailableError,
    apply_migrations,
    create_engine_from_url,
    create_session_factory,
    explain_connection_error,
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


class _HangUp(socketserver.BaseRequestHandler):
    """Closes at once: Windows takes seconds to say that nobody listens on a port."""


def test_lost_connection_becomes_an_application_error() -> None:
    with socketserver.TCPServer(("127.0.0.1", 0), _HangUp) as server:
        Thread(target=server.serve_forever, args=(0.01,), daemon=True).start()
        port = server.server_address[1]
        engine = create_engine_from_url(f"postgresql+psycopg://u:p@127.0.0.1:{port}/db")
        factory = create_session_factory(engine)
        with pytest.raises(DatabaseUnavailableError), SqlAlchemyUnitOfWork(factory) as uow:
            uow.accounts.list_all()
        engine.dispose()
        server.shutdown()


@pytest.mark.parametrize(
    ("detail", "expected"),
    [
        ('FATAL:  password authentication failed for user "x"', "contraseña"),
        ("FATAL:  la autentificación password falló para el usuario «x»", "contraseña"),
        ('FATAL:  database "x" does not exist', "no existe"),
        ("FATAL:  no existe la base de datos «x»", "no existe"),
        ("connection failed: Connection refused (0x0000274D/10061)", "no responde"),
        ("[Errno 11001] getaddrinfo failed", "host"),
    ],
)
def test_connection_errors_are_explained_in_spanish(detail: str, expected: str) -> None:
    explanation = explain_connection_error(detail)
    assert explanation is not None and expected in explanation


def test_unknown_connection_errors_keep_the_technical_detail() -> None:
    assert explain_connection_error("server closed the connection unexpectedly") is None
