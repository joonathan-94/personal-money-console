from __future__ import annotations

import json
import re
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from itertools import batched

from money_console import __version__
from money_console.application.errors import (
    ConflictError,
    ImportValidationError,
    ValidationError,
)
from money_console.application.ports import (
    BackupRepositoryPort,
    BackupTables,
    UnitOfWorkFactory,
)
from money_console.domain.account import Account
from money_console.domain.category import Category

# Increase it whenever a migration changes the tables, and say in _UPGRADES what changed.
BACKUP_SCHEMA_VERSION = 5
ROWS_PER_PIECE = 1000
_LAST_CHANGE = re.compile(r'"last_change": "([^"]*)"')


@dataclass(frozen=True, slots=True)
class BackupInfo:
    """What a backup contains, to let the user recognize it before restoring."""

    exported_at: datetime
    app_version: str
    counts: Mapping[str, int]


@dataclass(frozen=True, slots=True)
class RestoredBackup:
    """`account_ids` and `category_ids` map the previous internal ids to the new ones."""

    info: BackupInfo
    account_ids: Mapping[int, int]
    category_ids: Mapping[int, int]


class BackupService:
    def __init__(self, uow_factory: UnitOfWorkFactory) -> None:
        self._uow_factory = uow_factory

    def create(self) -> Iterator[str]:
        """Yield the text of a backup in pieces, so memory does not limit its size."""
        with self._uow_factory() as uow:
            uow.backups.freeze()
            yield from _render(uow.backups)

    def create_if_changed(self, previous: str | None) -> Iterator[str] | None:
        """Like create(), or None when there is no data or the last copy already has it.

        `previous` is how that copy begins, where it says which was its last change.
        """
        with self._uow_factory() as uow:
            last_change = uow.backups.last_change()
        if last_change is None:
            return None
        saved = _LAST_CHANGE.search(previous) if previous else None
        return None if saved and saved[1] == last_change else self.create()

    def inspect(self, text: str) -> BackupInfo:
        """Validate the structure, version and references of a backup."""
        info, tables = _parse(text)
        with self._uow_factory() as uow:
            uow.backups.parse(tables)
        return info

    def restore(
        self, text: str, save_safety_copy: Callable[[Iterable[str]], None]
    ) -> RestoredBackup:
        """Replace all the data in one transaction.

        The current data goes to `save_safety_copy` first; if that fails, nothing changes.
        """
        info, tables = _parse(text)
        try:
            with self._uow_factory() as uow:
                parsed = uow.backups.parse(tables)
                uow.backups.lock()
                save_safety_copy(_render(uow.backups))
                accounts, categories = uow.accounts.list_all(), uow.categories.list_all()
                uow.backups.replace_all(parsed)
                result = RestoredBackup(
                    info,
                    account_ids=_match_ids(accounts, uow.accounts.list_all()),
                    category_ids=_match_ids(categories, uow.categories.list_all()),
                )
                uow.commit()
        except (ConflictError, ValidationError) as exc:
            raise ImportValidationError(
                "El respaldo contiene datos que incumplen las reglas de la aplicación. "
                "No se cambió nada."
            ) from exc
        return result


def _render(backups: BackupRepositoryPort) -> Iterator[str]:
    """Write one row per line, which is compact and still easy to read."""
    content = {
        "type": "backup",
        "schema_version": BACKUP_SCHEMA_VERSION,
        "app_version": __version__,
        "exported_at": datetime.now(UTC).isoformat(),
        "last_change": backups.last_change(),
    }
    header = json.dumps(content, ensure_ascii=False, indent=1).removesuffix("\n}")
    yield f'{header},\n "data": {{'
    for number, (name, rows) in enumerate(backups.export_rows()):
        yield f"{',' if number else ''}\n  {json.dumps(name)}: ["
        separator = "\n"
        for piece in batched(rows, ROWS_PER_PIECE):
            yield separator + ",\n".join(piece)
            separator = ",\n"
        yield "\n  ]"
    yield "\n }\n}\n"


def _parse(text: str) -> tuple[BackupInfo, BackupTables]:
    try:
        content = json.loads(text)
    except (ValueError, RecursionError) as exc:
        raise ImportValidationError("El archivo está dañado o no es un respaldo.") from exc
    if not isinstance(content, dict) or content.get("type") != "backup":
        raise ImportValidationError("El archivo no es un respaldo de Personal Money Console.")

    app_version, version = content.get("app_version"), content.get("schema_version")
    if type(version) is not int or version < 1 or not isinstance(app_version, str):
        raise ImportValidationError("El respaldo no indica con qué versión se creó.")
    if version > BACKUP_SCHEMA_VERSION:
        raise ImportValidationError(
            f"El respaldo se creó con la versión {app_version}, que guarda los datos en un "
            "formato distinto. Actualiza la aplicación para restaurarlo."
        )

    try:
        exported_at = datetime.fromisoformat(content["exported_at"])
    except (KeyError, TypeError, ValueError) as exc:
        raise ImportValidationError("El respaldo no indica cuándo se creó.") from exc
    data = content.get("data")
    if not isinstance(data, dict) or not all(
        isinstance(rows, list) and all(isinstance(row, dict) for row in rows)
        for rows in data.values()
    ):
        raise ImportValidationError("El respaldo está incompleto.")
    for older in range(version, BACKUP_SCHEMA_VERSION):
        data = _UPGRADES[older](data)
    info = BackupInfo(exported_at, app_version, {name: len(rows) for name, rows in data.items()})
    return info, data


def _add_recurring(tables: BackupTables) -> BackupTables:
    return {"recurring_items": [], "recurring_dates": [], **tables}


def _add_plans(tables: BackupTables) -> BackupTables:
    return {"monthly_plans": [], **tables}


def _add_changes(tables: BackupTables) -> BackupTables:
    events = [{**event, "changes": None} for event in tables.get("audit_events", ())]
    return {**tables, "audit_events": events}


def _add_cards(tables: BackupTables) -> BackupTables:
    terms = dict.fromkeys(("closing_day", "due_day", "credit_limit", "minimum_percent"))
    return {
        **tables,
        "accounts": [{**account, **terms} for account in tables.get("accounts", ())],
        "movements": [
            {**movement, "installments": None} for movement in tables.get("movements", ())
        ],
    }


# How to read what each older version saved: one step per version, applied in order.
_UPGRADES: Mapping[int, Callable[[BackupTables], BackupTables]] = {
    1: _add_recurring,
    2: _add_plans,
    3: _add_changes,
    4: _add_cards,
}


def _match_ids[T: (Account, Category)](before: Sequence[T], after: Sequence[T]) -> dict[int, int]:
    new_ids = {entity.uuid: entity.id for entity in after}
    return {entity.id: new_ids[entity.uuid] for entity in before if entity.uuid in new_ids}
