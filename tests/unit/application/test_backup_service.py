from __future__ import annotations

import json
from collections.abc import Iterable

import pytest

from money_console.application import backup_service
from money_console.application.backup_service import BACKUP_SCHEMA_VERSION
from money_console.application.errors import FileAccessError, ImportValidationError
from money_console.infrastructure.automatic_backups import HEADER_LENGTH
from money_console.infrastructure.backup_repository import TABLES
from money_console.infrastructure.models import Base


def _changed(text: str, **changes) -> str:
    return json.dumps(json.loads(text) | changes)


def test_backup_identifies_itself(services) -> None:
    text = "".join(services.backups.create())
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
        ({"schema_version": 0}, "con qué versión"),
        ({"schema_version": True}, "con qué versión"),
        ({"app_version": None}, "con qué versión"),
        ({"exported_at": "ayer"}, "cuándo"),
        ({"data": []}, "incompleto"),
        ({"data": {"accounts": [1]}}, "incompleto"),
    ],
)
def test_incompatible_backups(services, changes, expected) -> None:
    text = "".join(services.backups.create())
    with pytest.raises(ImportValidationError, match=expected):
        services.backups.inspect(_changed(text, **changes))
    for broken in ("", text[:-20], "[" * 100_000):
        with pytest.raises(ImportValidationError):
            services.backups.inspect(broken)


@pytest.mark.parametrize(
    ("version", "added_later"),
    [
        (1, ("recurring_items", "recurring_dates", "monthly_plans")),
        (2, ("monthly_plans",)),
        (3, ()),
        (4, ()),
    ],
)
def test_backups_of_older_versions_are_brought_up_to_date(
    services, uow, version, added_later
) -> None:
    uow.backups.tables["accounts"] = [{"name": "Caja"}]
    uow.backups.tables["movements"] = [{"amount": "10"}]
    event = {"summary": "Created."} | ({"changes": {"name": [None, "Caja"]}} if version > 3 else {})
    uow.backups.tables["audit_events"] = [event]
    content = json.loads("".join(services.backups.create()))
    for added in added_later:
        del content["data"][added]
    older = json.dumps(content | {"schema_version": version, "app_version": "0.5.0"})
    info = services.backups.inspect(older)
    assert (info.app_version, info.counts["accounts"], info.counts["monthly_plans"]) == (
        "0.5.0",
        1,
        0,
    )
    services.backups.restore(older, lambda pieces: "".join(pieces))
    terms = dict.fromkeys(("closing_day", "due_day", "credit_limit", "minimum_percent"))
    assert uow.backups.tables["accounts"] == [{"name": "Caja", **terms}]
    assert uow.backups.tables["movements"] == [{"amount": "10", "installments": None}]
    assert all(uow.backups.tables[added] == [] for added in added_later)
    assert uow.backups.tables["audit_events"] == [{"changes": None, **event}]
    if added_later:
        with pytest.raises(ImportValidationError):
            services.backups.inspect(json.dumps(content))


def test_nothing_changes_without_a_safety_copy(services, uow) -> None:
    text = "".join(services.backups.create())

    def fail(_current: Iterable[str]) -> None:
        raise FileAccessError("Disco lleno")

    replaced = []
    uow.backups.on_replace = lambda: replaced.append(True)
    with pytest.raises(FileAccessError):
        services.backups.restore(text, fail)
    assert (replaced, uow.commits) == ([], 0)

    copies = []
    services.backups.restore(text, lambda pieces: copies.append("".join(pieces)))
    assert json.loads(copies[0])["type"] == "backup"
    assert (replaced, uow.commits) == ([True], 1)


def test_a_new_backup_is_made_only_when_the_data_changed(services, uow) -> None:
    assert services.backups.create_if_changed(None) is None, "There is nothing to keep yet."
    uow.backups.tables["accounts"] = [{"name": "Caja"}]
    first = "".join(services.backups.create_if_changed(None))
    assert services.backups.create_if_changed(first) is None
    assert services.backups.create_if_changed(first[:HEADER_LENGTH]) is None
    for without_mark in ("dañado", _changed(first, last_change=None)):
        assert services.backups.create_if_changed(without_mark) is not None
    uow.backups.tables["accounts"] = [{"name": "Banco"}]
    second = "".join(services.backups.create_if_changed(first))
    assert json.loads(second)["data"]["accounts"] == [{"name": "Banco"}]


def test_a_backup_is_json_with_a_row_per_line(services, uow, monkeypatch) -> None:
    monkeypatch.setattr(backup_service, "ROWS_PER_PIECE", 1)
    uow.backups.tables["accounts"] = [
        {"name": 'Año "1"\n{x}, [y]', "is_active": True, "note": None},
        {"name": "", "is_active": False, "note": "\\"},
    ]
    text = "".join(services.backups.create())
    assert json.loads(text)["data"] == uow.backups.tables
    assert sum('"is_active"' in line for line in text.splitlines()) == 2


def test_every_table_is_in_the_backup() -> None:
    """If this fails after a migration, increase BACKUP_SCHEMA_VERSION and add its _UPGRADES."""
    assert set(backup_service._UPGRADES) == set(range(1, BACKUP_SCHEMA_VERSION))
    assert {table.name for table in TABLES} == set(Base.metadata.tables)
    columns = sum(len(table.columns) for table in TABLES)
    assert (BACKUP_SCHEMA_VERSION, len(TABLES), columns) == (5, 15, 152)
