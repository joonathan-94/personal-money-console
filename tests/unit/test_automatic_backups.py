from __future__ import annotations

from datetime import datetime
from pathlib import Path

import pytest

from money_console.application.errors import FileAccessError
from money_console.infrastructure.automatic_backups import (
    HEADER_LENGTH,
    back_up_if_due,
    database_folder,
    list_automatic_backups,
)
from money_console.infrastructure.files import read_text_file, write_text_file

NOON = datetime(2026, 3, 10, 12)


def _run(folder: Path, now: datetime, *, text: str | None = "x", days: int = 1, keep: int = 10):
    received: list[str | None] = []

    def create(previous: str | None) -> str | None:
        received.append(previous)
        return text

    path = back_up_if_due(create, folder, every_days=days, keep=keep, now=now)
    return path, received


def _names(folder: Path) -> list[str]:
    return sorted(path.name for path in folder.iterdir())


@pytest.mark.parametrize(
    ("last", "days", "is_due"),
    [
        ("2026-03-10_000001", 1, False),
        ("2026-03-09_235959", 1, True),  # Another day, although it was minutes ago.
        ("2026-03-04_120000", 7, False),
        ("2026-03-03_235959", 7, True),
        ("2026-03-11_120000", 1, True),  # The clock was wrong: never wait for that day.
    ],
)
def test_when_a_backup_is_due(tmp_path: Path, last: str, days: int, is_due: bool) -> None:
    write_text_file(tmp_path / f"auto_{last}.json.gz", "anterior")
    path, received = _run(tmp_path, NOON, days=days)
    assert (path is not None) is is_due
    assert received == (["anterior"] if is_due else [])


def test_first_backup_creates_the_folder(tmp_path: Path) -> None:
    folder = tmp_path / "a" / "b"
    path, received = _run(folder, NOON)
    assert received == [None]
    assert path == folder / "auto_2026-03-10_120000.json.gz"
    (backup,) = list_automatic_backups(folder)
    assert (backup.path, backup.created_at, backup.size) == (path, NOON, path.stat().st_size)
    assert read_text_file(path) == "x"


def test_only_old_automatic_copies_are_deleted(tmp_path: Path) -> None:
    others = [
        "respaldo_2026-01-01_1000.json",
        "seguridad_2026-01-01_100000.json",
        "auto_mio.json",
        "auto_2026-01-01_100000.json.bak",
        "auto_2026-01-01_100000.json.gz.tmp",
    ]
    # The ones made before they were compressed take part too.
    copies = [f"auto_2026-03-0{day}_100000.json{'.gz' * (day > 4)}" for day in range(1, 6)]
    for name in others + copies:
        (tmp_path / name).write_text("", encoding="utf-8")
    _run(tmp_path, NOON, keep=3)
    kept = [*copies[-2:], "auto_2026-03-10_120000.json.gz"]
    assert _names(tmp_path) == sorted(others + kept)


def test_nothing_is_deleted_without_a_new_copy(tmp_path: Path, monkeypatch) -> None:
    names = [f"auto_2026-03-0{day}_100000.json" for day in range(1, 6)]
    for name in names:
        (tmp_path / name).write_text("", encoding="utf-8")
    assert _run(tmp_path, NOON, text=None, keep=1)[0] is None
    assert _names(tmp_path) == names

    def fail(*_args, **_kwargs) -> None:
        raise PermissionError

    monkeypatch.setattr(Path, "open", fail)
    with pytest.raises(FileAccessError):
        _run(tmp_path, NOON, keep=1)
    assert _names(tmp_path) == names


def test_a_damaged_copy_is_replaced(tmp_path: Path) -> None:
    """It says it has the last changes, but it could not be restored."""
    damaged = tmp_path / "auto_2026-03-01_100000.json.gz"
    write_text_file(damaged, "x" * 5000)
    damaged.write_bytes(damaged.read_bytes()[:-6])
    path, received = _run(tmp_path, NOON)
    assert (path is not None, received) == (True, [None])


def test_only_the_beginning_of_the_last_copy_is_read(tmp_path: Path) -> None:
    write_text_file(tmp_path / "auto_2026-03-01_100000.json.gz", "ñ" * 5000)
    _path, (received,) = _run(tmp_path, NOON)
    assert received == "ñ" * (HEADER_LENGTH // 2)


def test_each_database_has_its_folder(tmp_path: Path) -> None:
    assert database_folder(tmp_path, "money_console").name == "money_console"
    assert database_folder(tmp_path, "../año 1").parent == tmp_path
    assert database_folder(tmp_path, "").parent == tmp_path
