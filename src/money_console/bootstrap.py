from __future__ import annotations

import logging
import sys
from dataclasses import dataclass, replace
from pathlib import Path

from sqlalchemy import Engine
from sqlalchemy.orm import Session, sessionmaker

from money_console.application import AppServices
from money_console.config.paths import AppPaths, ensure_app_directories, get_app_paths
from money_console.config.settings import AppSettings, load_settings, load_user_settings
from money_console.domain.user import User
from money_console.infrastructure.database import (
    FIRST_SCHEMA,
    DatabaseDiagnostics,
    check_database_diagnostics,
    create_engine_from_url,
    create_session_factory,
)
from money_console.infrastructure.logging_setup import configure_logging
from money_console.infrastructure.rate_provider import MindicadorRateProvider
from money_console.infrastructure.unit_of_work import SqlAlchemyUnitOfWork


@dataclass(slots=True)
class AppContext:
    paths: AppPaths
    settings: AppSettings
    engine: Engine | None
    session_factory: sessionmaker[Session] | None
    diagnostics: DatabaseDiagnostics
    services: AppServices | None = None
    user: User | None = None


def build_services(session_factory: sessionmaker[Session], settings: AppSettings) -> AppServices:
    network = settings.network
    rate_provider = (
        MindicadorRateProvider(network.rate_provider_url, network.rate_query_timeout_seconds)
        if network.external_rates_enabled
        else None
    )
    return AppServices.build(lambda: SqlAlchemyUnitOfWork(session_factory), rate_provider)


def apply_settings(context: AppContext, settings: AppSettings) -> None:
    """Make new settings effective without restarting the application."""
    context.settings = settings
    if context.session_factory is not None:
        context.services = build_services(context.session_factory, settings)


def open_session(context: AppContext, user: User) -> AppContext:
    """Return the context of one user, which only reaches the finances of that user."""
    url = context.engine.url.render_as_string(hide_password=False)
    engine = create_engine_from_url(url, schema=user.schema)
    session_factory = create_session_factory(engine)
    paths, settings = context.paths, context.settings
    if user.schema != FIRST_SCHEMA:
        # The first user keeps the preferences of before there were users.
        paths = replace(
            paths,
            config_file=paths.config_dir / "users" / f"{user.schema}.toml",
            system_config_file=paths.config_file,
        )
        settings = load_user_settings(settings, paths.config_file)
    return replace(
        context,
        paths=paths,
        settings=settings,
        engine=engine,
        session_factory=session_factory,
        services=build_services(session_factory, settings),
        user=user,
    )


def is_packaged() -> bool:
    return getattr(sys, "frozen", False)


def resolve_alembic_script_location() -> Path:
    if is_packaged():
        # Never the working folder: it could hold the migrations of another program.
        return Path(sys._MEIPASS) / "alembic"
    candidate = Path("alembic")
    if candidate.is_dir():
        return candidate
    repo_root = Path(__file__).resolve().parents[2]
    repo_candidate = repo_root / "alembic"
    if repo_candidate.is_dir():
        return repo_candidate
    return candidate


def bootstrap(
    *,
    paths: AppPaths | None = None,
    config_file: Path | None = None,
    env_files: tuple[Path, ...] | None = None,
    check_db: bool = True,
) -> AppContext:
    resolved_paths = paths or get_app_paths()
    ensure_app_directories(resolved_paths)
    settings = load_settings(
        resolved_paths,
        config_file=config_file,
        env_files=env_files,
    )
    configure_logging(settings.logging, resolved_paths.log_file)
    logger = logging.getLogger(__name__)

    engine: Engine | None = None
    session_factory: sessionmaker[Session] | None = None
    diagnostics: DatabaseDiagnostics

    database_url = (settings.database_url or "").strip()
    if not database_url:
        diagnostics = DatabaseDiagnostics(
            available=False,
            message=(
                "Pulsa «Crear la base por mí…» o escribe los datos de una base que ya tengas."
            ),
        )
        logger.info("Database URL not configured; starting without database connection.")
    else:
        try:
            engine = create_engine_from_url(database_url)
            session_factory = create_session_factory(engine)
            diagnostics = (
                check_database_diagnostics(
                    engine,
                    script_location=resolve_alembic_script_location(),
                )
                if check_db
                else DatabaseDiagnostics(
                    available=True,
                    message="Database check skipped.",
                )
            )
        except Exception as exc:
            diagnostics = DatabaseDiagnostics(
                available=False,
                message="No se pudo iniciar la conexión a la base de datos.",
                details=str(exc),
            )
            logger.error(
                "Failed to initialize database connection (%s).",
                type(exc).__name__,
            )
            engine = None
            session_factory = None

    logger.info("Bootstrap completed: %s", diagnostics.message)
    return AppContext(
        paths=resolved_paths,
        settings=settings,
        engine=engine,
        session_factory=session_factory,
        diagnostics=diagnostics,
        services=build_services(session_factory, settings) if session_factory else None,
    )
