from __future__ import annotations

import json
import os
import re
import tomllib
from collections.abc import Mapping
from pathlib import Path
from threading import Lock
from typing import Any, Literal

from dotenv import dotenv_values
from pydantic import BaseModel, Field, ValidationError
from pydantic_settings import BaseSettings, SettingsConfigDict

from money_console.config.paths import AppPaths, ensure_app_directories, get_app_paths

# Preferences are saved from the UI and from worker threads.
_SAVE_LOCK = Lock()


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


class BudgetSettings(BaseModel):
    alert_threshold_percent: int = Field(default=80, ge=1, le=100)


class BackupSettings(BaseModel):
    frequency: Literal["daily", "weekly", "never"] = "daily"
    keep: int = Field(default=10, ge=1, le=100)
    folder: str | None = None


class SecuritySettings(BaseModel):
    lock_minutes: int = Field(default=15, ge=0, le=240)  # 0: never lock.


class UiSettings(BaseModel):
    theme: Literal["system", "light", "dark", "matrix"] = "system"
    text_size: Literal["normal", "large", "extra"] = "normal"
    high_contrast: bool = False
    warm_colors: bool = False
    animations: bool = True
    suggestions: bool = True
    last_export_dir: str | None = None
    last_backup_dir: str | None = None
    window_geometry: str | None = None
    default_account_id: int | None = None
    default_category_id: int | None = None


class AppSettings(BaseSettings):
    general: GeneralSettings = Field(default_factory=GeneralSettings)
    network: NetworkSettings = Field(default_factory=NetworkSettings)
    logging: LoggingSettings = Field(default_factory=LoggingSettings)
    budgets: BudgetSettings = Field(default_factory=BudgetSettings)
    backups: BackupSettings = Field(default_factory=BackupSettings)
    security: SecuritySettings = Field(default_factory=SecuritySettings)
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

[budgets]
alert_threshold_percent = 80

[backups]
frequency = "daily"
keep = 10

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
        values |= {k: v for k, v in dotenv_values(env_file).items() if v is not None}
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


USER_SECTIONS = ("general", "budgets", "backups", "ui")


def load_user_settings(system: AppSettings, user_file: Path) -> AppSettings:
    """Return the settings of the system with the preferences of one user.

    A new user starts with the initial preferences, never with those of someone else.
    """
    ensure_default_config_file(user_file)
    try:
        with user_file.open("rb") as handle:
            data = tomllib.load(handle)
        own = {
            name: AppSettings.model_fields[name].annotation.model_validate(data.get(name, {}))
            for name in USER_SECTIONS
        }
    except (OSError, tomllib.TOMLDecodeError, ValidationError) as exc:
        raise SettingsError(f"Failed to read config file {user_file}: {exc}") from exc
    return system.model_copy(update=own)


def save_preferences(
    config_file: Path,
    settings: AppSettings,
    changes: Mapping[str, Mapping[str, Any]],
    *,
    system_file: Path | None = None,
) -> AppSettings:
    """Store changed values per section in config.toml and return the resulting settings.

    Values set to None are removed from the file. Other existing entries are kept.
    """
    try:
        updated_sections = {
            section: type(getattr(settings, section)).model_validate(
                {**getattr(settings, section).model_dump(), **values}
            )
            for section, values in changes.items()
        }
    except ValidationError as exc:
        raise SettingsError(f"Invalid application settings: {exc}") from exc

    # Sections that are not of a user go to the file of the system, when there are two.
    files: dict[Path, dict[str, Mapping[str, Any]]] = {}
    for section, values in changes.items():
        shared = system_file is not None and section not in USER_SECTIONS
        files.setdefault(system_file if shared else config_file, {})[section] = values
    for path, sections in files.items():
        _write_sections(path, sections)
    return settings.model_copy(update=updated_sections)


def _write_sections(config_file: Path, changes: Mapping[str, Mapping[str, Any]]) -> None:
    ensure_default_config_file(config_file)
    try:
        with _SAVE_LOCK:
            merged = _deep_merge(tomllib.loads(config_file.read_text(encoding="utf-8")), changes)
            temporary = config_file.with_suffix(".toml.tmp")
            temporary.write_text(_render_toml(merged), encoding="utf-8")
            temporary.replace(config_file)
    except (OSError, tomllib.TOMLDecodeError) as exc:
        raise SettingsError(f"Failed to write config file {config_file}: {exc}") from exc


def _toml_key(key: str) -> str:
    return key if re.fullmatch(r"[A-Za-z0-9_-]+", key) else json.dumps(key, ensure_ascii=False)


def _render_toml(data: Mapping[str, Any], prefix: str = "") -> str:
    """Render tables of scalars and lists, which is all config.toml contains."""
    blocks: list[str] = []
    scalars = {k: v for k, v in data.items() if v is not None and not isinstance(v, Mapping)}
    if scalars:
        blocks.append(
            "".join(
                f"{_toml_key(key)} = {json.dumps(value, ensure_ascii=False, default=str)}\n"
                for key, value in scalars.items()
            )
        )
    for key, value in data.items():
        if isinstance(value, Mapping):
            path = f"{prefix}{_toml_key(key)}"
            blocks.append(f"[{path}]\n{_render_toml(value, f'{path}.')}")
    return "\n".join(blocks)


def require_database_url(settings: AppSettings) -> str:
    url = (settings.database_url or "").strip()
    if not url:
        raise SettingsError(
            "MONEY_CONSOLE_DATABASE_URL is not configured. "
            "Copy .env.example to .env and set your local PostgreSQL URL."
        )
    return url
