from __future__ import annotations

import os
import tomllib
from collections.abc import Mapping
from pathlib import Path
from typing import Any, Literal

from dotenv import dotenv_values
from pydantic import BaseModel, Field, ValidationError
from pydantic_settings import BaseSettings, SettingsConfigDict

from money_console.config.paths import AppPaths, ensure_app_directories, get_app_paths


class SettingsError(Exception):
    """Raised when application settings cannot be loaded or validated."""


class GeneralSettings(BaseModel):
    base_currency: Literal["CLP", "USD", "UF"] = "CLP"
    language: Literal["es"] = "es"


class NetworkSettings(BaseModel):
    rate_provider_url: str = "https://mindicador.cl/api"
    rate_query_timeout_seconds: int = Field(default=5, ge=1, le=60)
    external_rates_enabled: bool = True


class LoggingSettings(BaseModel):
    level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = "INFO"
    file_max_bytes: int = Field(default=5_242_880, ge=1024)
    file_backup_count: int = Field(default=3, ge=0)


class UiSettings(BaseModel):
    last_export_dir: str | None = None
    last_backup_dir: str | None = None
    window_geometry: str | None = None


class AppSettings(BaseSettings):
    general: GeneralSettings = Field(default_factory=GeneralSettings)
    network: NetworkSettings = Field(default_factory=NetworkSettings)
    logging: LoggingSettings = Field(default_factory=LoggingSettings)
    ui: UiSettings = Field(default_factory=UiSettings)
    database_url: str | None = None
    test_database_url: str | None = None

    model_config = SettingsConfigDict(
        env_prefix="MONEY_CONSOLE_",
        env_nested_delimiter="__",
        extra="ignore",
    )


DEFAULT_CONFIG_TOML = """\
[general]
base_currency = "CLP"
language = "es"

[network]
rate_provider_url = "https://mindicador.cl/api"
rate_query_timeout_seconds = 5
external_rates_enabled = true

[logging]
level = "INFO"
file_max_bytes = 5242880
file_backup_count = 3

[ui]
"""


def _deep_merge(base: dict[str, Any], override: Mapping[str, Any]) -> dict[str, Any]:
    result = dict(base)
    for key, value in override.items():
        if isinstance(value, Mapping) and isinstance(result.get(key), dict):
            result[key] = _deep_merge(result[key], value)
        else:
            result[key] = value
    return result


def _env_overrides(
    environ: Mapping[str, str],
    prefix: str = "MONEY_CONSOLE_",
) -> dict[str, Any]:
    overrides: dict[str, Any] = {}
    for raw_key, raw_value in environ.items():
        if not raw_key.startswith(prefix):
            continue
        key = raw_key[len(prefix) :].lower()
        if not key:
            continue
        parts = key.split("__")
        target = overrides
        for part in parts[:-1]:
            existing = target.get(part)
            if not isinstance(existing, dict):
                existing = {}
                target[part] = existing
            target = existing
        target[parts[-1]] = raw_value
    return overrides


def _dotenv_overrides(env_files: tuple[Path, ...]) -> dict[str, Any]:
    values: dict[str, str] = {}
    for env_file in env_files:
        if not env_file.is_file():
            continue
        loaded = dotenv_values(env_file)
        for key, value in loaded.items():
            if value is not None:
                values[key] = value
    return _env_overrides(values)


def ensure_default_config_file(config_file: Path) -> None:
    config_file.parent.mkdir(parents=True, exist_ok=True)
    if not config_file.exists():
        config_file.write_text(DEFAULT_CONFIG_TOML, encoding="utf-8")


def load_settings(
    paths: AppPaths | None = None,
    *,
    config_file: Path | None = None,
    env_files: tuple[Path, ...] | None = None,
    environ: Mapping[str, str] | None = None,
) -> AppSettings:
    resolved_paths = paths or get_app_paths()
    ensure_app_directories(resolved_paths)
    resolved_config_file = config_file or resolved_paths.config_file
    ensure_default_config_file(resolved_config_file)

    try:
        with resolved_config_file.open("rb") as handle:
            toml_data = tomllib.load(handle)
    except (OSError, tomllib.TOMLDecodeError) as exc:
        raise SettingsError(f"Failed to read config file {resolved_config_file}: {exc}") from exc

    resolved_env_files = (
        (resolved_paths.env_file, Path.cwd() / ".env") if env_files is None else env_files
    )

    merged: dict[str, Any] = {}
    merged = _deep_merge(merged, toml_data)
    merged = _deep_merge(merged, _dotenv_overrides(resolved_env_files))
    merged = _deep_merge(
        merged,
        _env_overrides(os.environ if environ is None else environ),
    )

    try:
        return AppSettings.model_validate(merged)
    except ValidationError as exc:
        raise SettingsError(f"Invalid application settings: {exc}") from exc


def require_database_url(settings: AppSettings) -> str:
    url = (settings.database_url or "").strip()
    if not url:
        raise SettingsError(
            "MONEY_CONSOLE_DATABASE_URL is not configured. "
            "Copy .env.example to .env and set your local PostgreSQL URL."
        )
    return url
