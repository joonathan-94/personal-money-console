from __future__ import annotations

import json

import pytest

from money_console.application.backup_service import BACKUP_SCHEMA_VERSION
from money_console.application.errors import FileAccessError, ImportValidationError
from money_console.infrastructure.backup_repository import TABLES
from money_console.infrastructure.models import Base


def _changed(text: str, **changes) -> str:
    return json.dumps(json.loads(text) | changes)


def test_backup_identifies_itself(services) -> None:
    text = services.backups.create()
    content = json.loads(text)
    assert (content["type"], content["schema_version"]) == ("backup", BACKUP_SCHEMA_VERSION)
    info = services.backups.inspect(text)
    assert (info.app_version, info.exported_at.isoformat()) == (
        content["app_version"],
        content["exported_at"],
    )


@pytest.mark.parametrize(
    ("changes", "expected"),
    [
        ({"type": "report"}, "no es un respaldo"),
        ({"schema_version": BACKUP_SCHEMA_VERSION + 1}, "Actualiza la aplicación"),
        ({"schema_version": 0}, "Restáuralo con esa versión"),
        ({"schema_version": True}, "con qué versión"),
        ({"app_version": None}, "con qué versión"),
        ({"exported_at": "ayer"}, "cuándo"),
        ({"data": []}, "incompleto"),
        ({"data": {"accounts": [1]}}, "incompleto"),
    ],
)
def test_incompatible_backups(services, changes, expected) -> None:
    text = services.backups.create()
    with pytest.raises(ImportValidationError, match=expected):
        services.backups.inspect(_changed(text, **changes))
    for broken in ("", text[:-20], "[" * 100_000):
        with pytest.raises(ImportValidationError):
            services.backups.inspect(broken)


def test_nothing_changes_without_a_safety_copy(services, uow) -> None:
    text = services.backups.create()

    def fail(_current: str) -> None:
        raise FileAccessError("Disco lleno")

    replaced = []
    uow.backups.on_replace = lambda: replaced.append(True)
    with pytest.raises(FileAccessError):
        services.backups.restore(text, fail)
    assert (replaced, uow.commits) == ([], 0)

    copies = []
    services.backups.restore(text, copies.append)
    assert json.loads(copies[0])["type"] == "backup"
    assert (replaced, uow.commits) == ([True], 1)


def test_a_new_backup_is_made_only_when_the_data_changed(services, uow) -> None:
    assert services.backups.create_if_changed(None) is None, "There is nothing to keep yet."
    uow.backups.tables["accounts"] = [{"name": "Caja"}]
    first = services.backups.create_if_changed(None)
    assert first is not None
    assert services.backups.create_if_changed(_changed(first, exported_at="otra")) is not None
    assert services.backups.create_if_changed(first) is None
    assert services.backups.create_if_changed(first.replace("20", "19", 1)) is None
    assert services.backups.create_if_changed("dañado") is not None
    uow.backups.tables["accounts"] = [{"name": "Banco"}]
    second = services.backups.create_if_changed(first)
    assert second is not None and json.loads(second)["data"]["accounts"] == [{"name": "Banco"}]


def test_the_text_is_the_usual_indented_json(services, uow) -> None:
    uow.backups.tables["accounts"] = [
        {"name": 'Año "1"\n{x}, [y]', "is_active": True, "note": None},
        {"name": "", "is_active": False, "note": "\\"},
    ]
    text = services.backups.create()
    assert text == json.dumps(json.loads(text), ensure_ascii=False, indent=1) + "\n"
    assert json.loads(text)["data"] == uow.backups.tables


def test_every_table_is_in_the_backup() -> None:
    """If this fails after a migration, also increase BACKUP_SCHEMA_VERSION."""
    assert {table.name for table in TABLES} == set(Base.metadata.tables)
    columns = sum(len(table.columns) for table in TABLES)
    assert (BACKUP_SCHEMA_VERSION, len(TABLES), columns) == (1, 12, 114)
