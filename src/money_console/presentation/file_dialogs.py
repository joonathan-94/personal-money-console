"""Choosing files, always starting in the folder used the last time."""

from __future__ import annotations

from collections.abc import Mapping
from enum import StrEnum
from pathlib import Path

from PySide6.QtCore import QStandardPaths
from PySide6.QtWidgets import QFileDialog, QWidget

from money_console.config.settings import AppSettings, save_preferences
from money_console.presentation.widgets import confirm


class Folder(StrEnum):
    """Preference that remembers the last folder of each kind of file."""

    EXPORTS = "last_export_dir"
    BACKUPS = "last_backup_dir"


def _last_folder(settings: AppSettings, folder: Folder) -> str:
    documents = QStandardPaths.StandardLocation.DocumentsLocation
    return getattr(settings.ui, folder) or QStandardPaths.writableLocation(documents)


def remember_folder(
    config_file: Path, settings: AppSettings, folder: Folder, path: Path
) -> AppSettings:
    return save_preferences(config_file, settings, {"ui": {folder.value: str(path.parent)}})


def choose_save_path(
    parent: QWidget,
    title: str,
    name: str,
    formats: Mapping[str, str],
    settings: AppSettings,
    folder: Folder,
) -> Path | None:
    """Ask where to save. `formats` maps each file suffix to its description."""
    filters = {f"{label} (*{suffix})": suffix for suffix, label in formats.items()}
    chosen, selected = QFileDialog.getSaveFileName(
        parent, title, str(Path(_last_folder(settings, folder)) / name), ";;".join(filters)
    )
    if not chosen:
        return None
    path = Path(chosen)
    if path.suffix.lower() in formats:
        return path
    path = path.with_name(path.name + filters.get(selected, next(iter(formats))))
    # The system dialog only asked about the name without the suffix.
    question = f"«{path.name}» ya existe. ¿Quieres reemplazarlo?"
    if path.exists() and not confirm(parent, title, question, "Reemplazar", danger=True):
        return None
    return path


def choose_open_path(
    parent: QWidget, title: str, file_filter: str, settings: AppSettings, folder: Folder
) -> Path | None:
    chosen, _ = QFileDialog.getOpenFileName(
        parent, title, _last_folder(settings, folder), file_filter
    )
    return Path(chosen) if chosen else None
