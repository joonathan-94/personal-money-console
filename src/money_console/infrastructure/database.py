from __future__ import annotations

import re
from dataclasses import dataclass
from enum import Enum, auto
from pathlib import Path

from alembic import command
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from alembic.util import CommandError
from sqlalchemy import Connection, Engine, create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import ArgumentError, SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker

from money_console.application.errors import DatabaseUnavailableError


class MigrationError(Exception):
    """Raised when Alembic migrations fail to apply."""


FIRST_SCHEMA = "public"
SYSTEM_SCHEMA = "app_system"
# A forgotten lock or an unforeseen query must not leave the application waiting forever.
STATEMENT_TIMEOUT = "60s"
LOCK_TIMEOUT = "10s"
_SPACE_NAME = re.compile(r"public|user_\d+")

_NEWER_DATABASE = (
    "Una versión más nueva de la aplicación ya actualizó esta base de datos. "
    "Instala la última versión para abrirla; tus datos no se modificaron."
)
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


def create_engine_from_url(
    database_url: str, *, echo: bool = False, schema: str = FIRST_SCHEMA
) -> Engine:
    """Return an engine that only sees the tables of one schema."""
    validated_url = validate_database_url(database_url)
    _check_space_name(schema)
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
            "options": (
                f"-csearch_path={schema} -cstatement_timeout={STATEMENT_TIMEOUT} "
                f"-clock_timeout={LOCK_TIMEOUT}"
            ),
        },
    )


def create_session_factory(engine: Engine) -> sessionmaker[Session]:
    return sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def _check_space_name(schema: str) -> None:
    if not _SPACE_NAME.fullmatch(schema):
        raise ValueError(f"Invalid schema name: {schema!r}")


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
    check_users: bool = True,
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
            message="Faltan archivos de la aplicación. Vuelve a instalarla.",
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
            message="Conexión correcta, pero no se pudo comprobar el estado de las tablas.",
            alembic_current=current_rev,
            alembic_head=None,
            pending_migrations=True,
            details=str(exc),
        )

    if is_newer:
        return DatabaseDiagnostics(
            available=False,
            message=_NEWER_DATABASE,
            alembic_current=current_rev,
            alembic_head=head_rev,
        )

    if check_users and current_rev == head_rev:
        try:
            spaces = _check_spaces(engine, resolved_script_location, script)
        except Exception as exc:
            return DatabaseDiagnostics(
                available=False,
                message="No se pudo comprobar el estado de los usuarios.",
                details=str(exc),
            )
        if spaces is _SpaceState.NEWER:
            return DatabaseDiagnostics(available=False, message=_NEWER_DATABASE)
        if spaces is _SpaceState.PENDING:
            return DatabaseDiagnostics(
                available=True,
                message="Conexión correcta. Falta preparar las tablas para esta versión.",
                pending_migrations=True,
            )

    pending = current_rev != head_rev
    message = (
        "Conexión correcta. Falta preparar las tablas para esta versión."
        if pending
        else "Conexión correcta. Las tablas están al día."
    )
    return DatabaseDiagnostics(
        available=True,
        message=message,
        alembic_current=current_rev,
        alembic_head=head_rev,
        pending_migrations=pending,
    )


class _SpaceState(Enum):
    CURRENT = auto()
    PENDING = auto()
    NEWER = auto()


def _check_spaces(engine: Engine, location: Path, finances: ScriptDirectory) -> _SpaceState:
    """Compare the revision of the users and of each of their spaces with the program."""
    system_location = location / "system"
    if not system_location.is_dir():
        return _SpaceState.CURRENT
    config = Config()
    config.set_main_option("script_location", str(system_location))
    system = ScriptDirectory.from_config(config)
    with engine.connect() as connection:
        revision = _revision_of(connection, SYSTEM_SCHEMA)
        checked = [(system, revision)]
        if revision is not None:
            checked += [
                (finances, _revision_of(connection, schema)) for schema in _user_spaces(connection)
            ]
    if any(not _knows_revision(script, current) for script, current in checked):
        return _SpaceState.NEWER
    if any(current != script.get_current_head() for script, current in checked):
        return _SpaceState.PENDING
    return _SpaceState.CURRENT


def _revision_of(connection: Connection, schema: str) -> str | None:
    options = {"version_table_schema": schema}
    return MigrationContext.configure(connection, opts=options).get_current_revision()


def _user_spaces(connection: Connection) -> list[str]:
    """Spaces of the users other than the first one, whose data is in "public"."""
    query = "SELECT schema_name FROM app_system.users WHERE schema_name LIKE 'user\\_%'"
    rows = connection.execute(text(query))
    return [row[0] for row in rows]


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
    """Update the finances of every user and the users themselves."""
    location = _resolve_script_location(script_location)
    _upgrade(database_url, location, alembic_config_path=alembic_config_path)
    if not (location / "system").is_dir():
        return
    _upgrade(database_url, location / "system")
    try:
        engine = create_engine_from_url(database_url)
        try:
            with engine.connect() as connection:
                spaces = _user_spaces(connection)
        finally:
            engine.dispose()
    except Exception as exc:
        raise MigrationError(f"Failed to read the users: {exc}") from exc
    for schema in spaces:
        apply_space_migrations(database_url, script_location=location, schema=schema)


def apply_space_migrations(database_url: str, *, script_location: Path, schema: str) -> None:
    """Create or update the tables of one user."""
    _check_space_name(schema)
    _upgrade(database_url, script_location, schema=schema)


def _upgrade(
    database_url: str,
    script_location: Path,
    *,
    schema: str | None = None,
    alembic_config_path: Path | str | None = None,
) -> None:
    if not script_location.is_dir():
        raise MigrationError(f"Alembic script directory not found: {script_location}")
    try:
        config = Config(str(alembic_config_path)) if alembic_config_path else Config()
        config.set_main_option("script_location", str(script_location))
        # ConfigParser treats "%" as interpolation; URL-encoded passwords contain it.
        escaped_url = validate_database_url(database_url).replace("%", "%%")
        config.set_main_option("sqlalchemy.url", escaped_url)
        if schema:
            config.attributes["schema"] = schema
        command.upgrade(config, "head")
    except Exception as exc:
        raise MigrationError(f"Failed to apply migrations: {exc}") from exc
