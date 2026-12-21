from __future__ import annotations

from money_console.config.paths import (
    APP_NAME,
    AppPaths,
    ensure_app_directories,
    get_app_paths,
)


def test_get_app_paths_structure() -> None:
    paths = get_app_paths()
    assert isinstance(paths, AppPaths)
    assert paths.config_file.name == "config.toml"
    assert paths.env_file.name == ".env"
    assert paths.log_file.name == "app.log"
    assert paths.config_dir.name == APP_NAME


def test_ensure_app_directories_creates_dirs(isolated_paths: AppPaths) -> None:
    assert not isolated_paths.config_dir.exists()
    assert not isolated_paths.log_dir.exists()

    ensure_app_directories(isolated_paths)

    assert isolated_paths.config_dir.is_dir()
    assert isolated_paths.log_dir.is_dir()
