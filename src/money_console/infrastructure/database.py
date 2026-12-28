from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from alembic import command
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from alembic.util import CommandError
from sqlalchemy import Engine, create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import ArgumentError, SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker

from money_console.application.errors import DatabaseUnavailableError


class MigrationError(Exception):
    """Raised when Alembic migrations fail to apply."""


_BAD_LOGIN = "El usuario o la contraseña no son correctos."
_MISSING_DATABASE = "La base de datos no existe en ese servidor. Créala o revisa el nombre."


@dataclass(frozen=True, slots=True)
class DatabaseDiagnostics:
    available: bool
    message: str
    alembic_current: str | None = None
    alembic_head: str | None = None
    pending_migrations: bool = False
    details: str | None = None
    can_create: bool = False  # Creating the database may solve the failure.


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
        hide_parameters=True,
        connect_args={
            "application_name": "money_console",
            "connect_timeout": 3,
        },
    )


def create_session_factory(engine: Engine) -> sessionmaker[Session]:
    return sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def _resolve_script_location(script_location: Path | str | None) -> Path:
    return Path("alembic") if script_location is None else Path(script_location)


def explain_connection_error(detail: str) -> str | None:
    """Return the likely cause of a failed connection, or None when it is not recognized.

    libpq gives no error code for failed connections, and the server may answer in English
    or Spanish, so the text is the only clue.
    """
    text_lower = detail.lower()
    if "password authentication" in text_lower or "autentifica" in text_lower:
        return _BAD_LOGIN
    missing = "does not exist" in text_lower or "no existe" in text_lower
    if missing and ('database "' in text_lower or "base de datos" in text_lower):
        return _MISSING_DATABASE
    if any(
        clue in text_lower
        for clue in ("connection refused", "timeout expired", "connection timeout", "10061")
    ):
        return "El servidor no responde. Revisa que PostgreSQL esté iniciado, el host y el puerto."
    if "getaddrinfo" in text_lower or "could not translate host" in text_lower:
        return "No se encontró el host indicado."
    return None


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
        detail = str(getattr(exc, "orig", None) or exc)
        cause = explain_connection_error(detail)
        return DatabaseDiagnostics(
            available=False,
            message=f"No se pudo conectar a PostgreSQL. {cause or ''}".strip(),
            details=None if cause else detail,
            can_create=cause in (_BAD_LOGIN, _MISSING_DATABASE),
        )

    resolved_script_location = _resolve_script_location(script_location)
    if not resolved_script_location.is_dir():
        return DatabaseDiagnostics(
            available=True,
            message="Conexión correcta, pero no se encontraron los scripts de migración.",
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
        is_newer = not _knows_revision(script, current_rev)
    except Exception as exc:
        return DatabaseDiagnostics(
            available=True,
            message="Conexión correcta, pero no se pudo comprobar el estado de las migraciones.",
            alembic_current=current_rev,
            alembic_head=None,
            pending_migrations=True,
            details=str(exc),
        )

    if is_newer:
        return DatabaseDiagnostics(
            available=False,
            message=(
                "Una versión más nueva de la aplicación ya actualizó esta base de datos. "
                "Instala la última versión para abrirla; tus datos no se modificaron."
            ),
            alembic_current=current_rev,
            alembic_head=head_rev,
        )

    pending = current_rev != head_rev
    message = (
        "Conexión correcta. Hay migraciones pendientes por aplicar."
        if pending
        else "Conexión correcta. El esquema está actualizado."
    )
    return DatabaseDiagnostics(
        available=True,
        message=message,
        alembic_current=current_rev,
        alembic_head=head_rev,
        pending_migrations=pending,
    )


def _knows_revision(script: ScriptDirectory, revision: str | None) -> bool:
    if revision is None:
        return True
    try:
        return script.get_revision(revision) is not None
    except CommandError:
        return False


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
