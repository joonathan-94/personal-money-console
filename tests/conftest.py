from __future__ import annotations

import pytest

from money_console.config.paths import AppPaths


@pytest.fixture
def isolated_paths(tmp_path) -> AppPaths:
    config_dir = tmp_path / "config"
    log_dir = tmp_path / "logs"
    return AppPaths(
        config_dir=config_dir,
        config_file=config_dir / "config.toml",
        env_file=config_dir / ".env",
        log_dir=log_dir,
        log_file=log_dir / "app.log",
    )
