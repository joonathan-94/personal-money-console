from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from alembic import command
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import Engine, create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import ArgumentError, SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker


class DatabaseUnavailableError(Exception):
    """Raised when the local PostgreSQL instance cannot be reached."""


class MigrationError(Exception):
    """Raised when Alembic migrations fail to apply."""


@dataclass(frozen=True, slots=True)
class DatabaseDiagnostics:
    available: bool
    message: str
    alembic_current: str | None = None
    alembic_head: str | None = None
    pending_migrations: bool = False
    details: str | None = None


def validate_database_url(database_url: str) -> str:
    try:
        url = make_url(database_url)
    except ArgumentError as exc:
        raise DatabaseUnavailableError(f"Invalid database URL: {exc}") from exc

    if url.get_backend_name() != "postgresql":
        raise DatabaseUnavailableError(
            f"Unsupported database backend '{url.get_backend_name()}'. PostgreSQL is required."
        )

    if url.drivername != "postgresql+psycopg":
        raise DatabaseUnavailableError("Database URL must use the 'postgresql+psycopg://' driver.")

    return database_url


def create_engine_from_url(database_url: str, *, echo: bool = False) -> Engine:
    validated_url = validate_database_url(database_url)
    return create_engine(
        validated_url,
        echo=echo,
        pool_pre_ping=True,
        pool_size=5,
        max_overflow=5,
        connect_args={
            "application_name": "money_console",
            "connect_timeout": 3,
        },
    )


def create_session_factory(engine: Engine) -> sessionmaker[Session]:
    return sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def _resolve_script_location(script_location: Path | str | None) -> Path:
    return Path("alembic") if script_location is None else Path(script_location)


def check_database_diagnostics(
    engine: Engine,
    *,
    script_location: Path | str | None = None,
) -> DatabaseDiagnostics:
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
            current_rev = MigrationContext.configure(connection).get_current_revision()
    except SQLAlchemyError as exc:
        return DatabaseDiagnostics(
            available=False,
            message="PostgreSQL is not reachable.",
            details=str(exc),
        )

    resolved_script_location = _resolve_script_location(script_location)
    if not resolved_script_location.is_dir():
        return DatabaseDiagnostics(
            available=True,
            message="Connected to PostgreSQL, but Alembic scripts were not found.",
            alembic_current=current_rev,
            alembic_head=None,
            pending_migrations=True,
            details=f"Missing script directory: {resolved_script_location}",
        )

    try:
        config = Config()
        config.set_main_option("script_location", str(resolved_script_location))
        script = ScriptDirectory.from_config(config)
        head_rev = script.get_current_head()
    except Exception as exc:
        return DatabaseDiagnostics(
            available=True,
            message="Connected to PostgreSQL, but Alembic status could not be checked.",
            alembic_current=current_rev,
            alembic_head=None,
            pending_migrations=True,
            details=str(exc),
        )

    pending = current_rev != head_rev
    message = (
        "Connected to PostgreSQL. Pending migrations must be applied."
        if pending
        else "Connected to PostgreSQL. Schema is up to date."
    )
    return DatabaseDiagnostics(
        available=True,
        message=message,
        alembic_current=current_rev,
        alembic_head=head_rev,
        pending_migrations=pending,
    )


def apply_migrations(
    database_url: str,
    *,
    script_location: Path | str = "alembic",
    alembic_config_path: Path | str | None = None,
) -> None:
    resolved_script_location = _resolve_script_location(script_location)
    if not resolved_script_location.is_dir():
        raise MigrationError(f"Alembic script directory not found: {resolved_script_location}")
    try:
        config = Config(str(alembic_config_path)) if alembic_config_path else Config()
        config.set_main_option("script_location", str(resolved_script_location))
        # ConfigParser treats "%" as interpolation; URL-encoded passwords contain it.
        escaped_url = validate_database_url(database_url).replace("%", "%%")
        config.set_main_option("sqlalchemy.url", escaped_url)
        command.upgrade(config, "head")
    except Exception as exc:
        raise MigrationError(f"Failed to apply migrations: {exc}") from exc
