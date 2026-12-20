from __future__ import annotations

import logging
import os
from logging.handlers import RotatingFileHandler
from pathlib import Path

from money_console.config.settings import LoggingSettings

LOG_FORMAT = "%(asctime)s %(levelname)s %(name)s %(message)s"


def _is_dev_mode(dev_mode: bool | None) -> bool:
    if dev_mode is not None:
        return dev_mode
    value = os.environ.get("MONEY_CONSOLE_DEV", "").strip().lower()
    return value in {"1", "true", "yes", "on"}


def configure_logging(
    settings: LoggingSettings,
    log_file: Path,
    *,
    console: bool | None = None,
) -> None:
    log_file.parent.mkdir(parents=True, exist_ok=True)
    root = logging.getLogger()
    for handler in root.handlers[:]:
        root.removeHandler(handler)
        handler.close()

    file_level = getattr(logging, settings.level)
    formatter = logging.Formatter(LOG_FORMAT)

    file_handler = RotatingFileHandler(
        log_file,
        maxBytes=settings.file_max_bytes,
        backupCount=settings.file_backup_count,
        encoding="utf-8",
    )
    file_handler.setLevel(file_level)
    file_handler.setFormatter(formatter)

    handlers: list[logging.Handler] = [file_handler]
    root_level = file_level
    if _is_dev_mode(console):
        console_handler = logging.StreamHandler()
        console_handler.setLevel(logging.DEBUG)
        console_handler.setFormatter(formatter)
        handlers.append(console_handler)
        root_level = min(root_level, logging.DEBUG)

    for handler in handlers:
        root.addHandler(handler)
    root.setLevel(root_level)
