"""Backups that the application makes by itself, and how many of them it keeps."""

from __future__ import annotations

import gzip
import logging
import re
import zlib
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from money_console.application.errors import FileAccessError
from money_console.infrastructure.files import GZIP_SUFFIX, write_text_file

logger = logging.getLogger(__name__)

NAME_FORMAT = "auto_%Y-%m-%d_%H%M%S.json"  # Up to version 0.5.0 they were not compressed.
HEADER_LENGTH = 1000
_READ_SIZE = 1 << 20


@dataclass(frozen=True, slots=True)
class AutomaticBackup:
    path: Path
    created_at: datetime
    size: int


def database_folder(root: Path, database: str) -> Path:
    """Give each database its own folder, so the copies of one never replace another's."""
    return root / (re.sub(r"[^\w-]", "_", database) or "base")


def list_automatic_backups(folder: Path) -> list[AutomaticBackup]:
    """Return the copies made by back_up_if_due(), the newest first; other files are ignored."""
    found = []
    try:
        for path in folder.glob("auto_*.json*"):
            try:
                created_at = datetime.strptime(path.name.removesuffix(GZIP_SUFFIX), NAME_FORMAT)
            except ValueError:
                continue
            found.append(AutomaticBackup(path, created_at, path.stat().st_size))
    except OSError as exc:
        raise FileAccessError(f"No se pudo leer la carpeta de respaldos «{folder}».") from exc
    return sorted(found, key=lambda backup: backup.created_at, reverse=True)


def back_up_if_due(
    create_if_changed: Callable[[str | None], Iterable[str] | None],
    folder: Path,
    *,
    every_days: int,
    keep: int,
    now: datetime,
) -> Path | None:
    """Save a copy when the last one is old and the data changed since then.

    `create_if_changed` receives how the last copy begins and returns the new one, or None.
    """
    previous = list_automatic_backups(folder)
    if previous and 0 <= (now.date() - previous[0].created_at.date()).days < every_days:
        return None
    text = create_if_changed(_header_or_none(previous[0].path) if previous else None)
    if text is None:
        return None
    path = folder / f"{now.strftime(NAME_FORMAT)}{GZIP_SUFFIX}"
    write_text_file(path, text, create_folder=True)
    # Only now, with the new copy stored, are the old ones expendable.
    for backup in previous[keep - 1 :]:
        try:
            backup.path.unlink(missing_ok=True)
        except OSError:
            logger.warning("Could not delete the old automatic backup %s", backup.path.name)
    logger.info("Automatic backup saved as %s", path.name)
    return path


def _header_or_none(path: Path) -> str | None:
    """A damaged or uncompressed copy counts as none, so a good one takes its place."""
    try:
        with gzip.open(path, "rb") as file:
            header = file.read(HEADER_LENGTH)
            while file.read(_READ_SIZE):
                pass  # Reading to the end is what finds out if it is damaged.
    except (OSError, EOFError, zlib.error):
        return None
    return header.decode("utf-8", errors="ignore")
