from __future__ import annotations

import pytest

from money_console.config.paths import AppPaths
from money_console.config.settings import (
    SettingsError,
    load_settings,
    require_database_url,
)


def test_load_settings_creates_default_config(isolated_paths: AppPaths) -> None:
    settings = load_settings(
        paths=isolated_paths,
        env_files=(isolated_paths.env_file,),
        environ={},
    )
    assert isolated_paths.config_file.is_file()
    assert settings.general.base_currency == "CLP"
    assert settings.general.language == "es"
    assert settings.network.external_rates_enabled is True
    assert settings.database_url is None


def test_env_file_overrides_config_toml(isolated_paths: AppPaths) -> None:
    isolated_paths.config_dir.mkdir(parents=True, exist_ok=True)
    isolated_paths.config_file.write_text(
        '[general]\nbase_currency = "CLP"\n',
        encoding="utf-8",
    )
    isolated_paths.env_file.write_text(
        "MONEY_CONSOLE_GENERAL__BASE_CURRENCY=USD\n",
        encoding="utf-8",
    )

    settings = load_settings(
        paths=isolated_paths,
        env_files=(isolated_paths.env_file,),
        environ={},
    )
    assert settings.general.base_currency == "USD"


def test_process_environment_overrides_env_file(isolated_paths: AppPaths) -> None:
    isolated_paths.config_dir.mkdir(parents=True, exist_ok=True)
    isolated_paths.env_file.write_text(
        "MONEY_CONSOLE_DATABASE_URL=postgresql+psycopg://u:p@localhost:5432/a\n",
        encoding="utf-8",
    )
    settings = load_settings(
        paths=isolated_paths,
        env_files=(isolated_paths.env_file,),
        environ={"MONEY_CONSOLE_DATABASE_URL": "postgresql+psycopg://u:p@localhost:5432/b"},
    )
    assert settings.database_url == "postgresql+psycopg://u:p@localhost:5432/b"


def test_invalid_settings_raises(isolated_paths: AppPaths) -> None:
    isolated_paths.config_dir.mkdir(parents=True, exist_ok=True)
    isolated_paths.config_file.write_text(
        '[general]\nbase_currency = "XYZ"\n',
        encoding="utf-8",
    )
    with pytest.raises(SettingsError):
        load_settings(
            paths=isolated_paths,
            env_files=(isolated_paths.env_file,),
            environ={},
        )


def test_require_database_url(isolated_paths: AppPaths) -> None:
    settings = load_settings(
        paths=isolated_paths,
        env_files=(isolated_paths.env_file,),
        environ={},
    )
    with pytest.raises(SettingsError):
        require_database_url(settings)


def test_require_database_url_returns_value(isolated_paths: AppPaths) -> None:
    url = "postgresql+psycopg://u:p@localhost:5432/money_console_dev"
    settings = load_settings(
        paths=isolated_paths,
        env_files=(isolated_paths.env_file,),
        environ={"MONEY_CONSOLE_DATABASE_URL": url},
    )
    assert require_database_url(settings) == url
