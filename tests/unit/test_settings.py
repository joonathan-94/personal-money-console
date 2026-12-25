from __future__ import annotations

import tomllib

import pytest

from money_console.config.paths import AppPaths
from money_console.config.settings import (
    SettingsError,
    load_settings,
    require_database_url,
    save_preferences,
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


def test_save_preferences_round_trip(isolated_paths: AppPaths) -> None:
    config_file = isolated_paths.config_file
    config_file.parent.mkdir(parents=True)
    config_file.write_text(
        'custom = "propio"\n[ui]\ndefault_category_id = 3\n'
        'last_export_dir = "C:\\\\Mis \\"datos\\""\n'
        "[extra.sub]\nvalues = [1, 2]\n",
        encoding="utf-8",
    )
    settings = load_settings(paths=isolated_paths, env_files=(), environ={})
    changes = {
        "general": {"base_currency": "USD"},
        "network": {"external_rates_enabled": False},
        "ui": {"default_account_id": 7, "default_category_id": None},
    }
    updated = save_preferences(config_file, settings, changes)

    assert updated.general.base_currency == "USD"
    assert load_settings(paths=isolated_paths, env_files=(), environ={}) == updated
    assert updated.ui.last_export_dir == 'C:\\Mis "datos"'
    raw = tomllib.loads(config_file.read_text(encoding="utf-8"))
    assert raw["custom"] == "propio"
    assert raw["extra"] == {"sub": {"values": [1, 2]}}
    assert "default_category_id" not in raw["ui"]


def test_save_preferences_rejects_invalid_values(isolated_paths: AppPaths) -> None:
    settings = load_settings(paths=isolated_paths, env_files=(), environ={})
    before = isolated_paths.config_file.read_text(encoding="utf-8")
    with pytest.raises(SettingsError):
        save_preferences(
            isolated_paths.config_file, settings, {"network": {"rate_query_timeout_seconds": 0}}
        )
    assert isolated_paths.config_file.read_text(encoding="utf-8") == before
