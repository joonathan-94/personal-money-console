from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from platformdirs import user_config_dir, user_log_dir

APP_NAME = "money_console"


@dataclass(frozen=True, slots=True)
class AppPaths:
    config_dir: Path
    config_file: Path
    env_file: Path
    log_dir: Path
    log_file: Path
    system_config_file: Path | None = None
    """Set when config_file holds only the preferences of one user."""

    @property
    def backup_dir(self) -> Path:
        """Where the safety copies made before restoring a backup are kept."""
        return self.config_dir / "backups"

    @property
    def automatic_backup_dir(self) -> Path:
        return self.backup_dir / "auto"


def get_app_paths() -> AppPaths:
    config_dir = Path(user_config_dir(APP_NAME, appauthor=False))
    log_dir = Path(user_log_dir(APP_NAME, appauthor=False))
    return AppPaths(
        config_dir=config_dir,
        config_file=config_dir / "config.toml",
        env_file=config_dir / ".env",
        log_dir=log_dir,
        log_file=log_dir / "app.log",
    )


def ensure_app_directories(paths: AppPaths) -> None:
    paths.config_dir.mkdir(parents=True, exist_ok=True)
    paths.log_dir.mkdir(parents=True, exist_ok=True)
