from __future__ import annotations

from pathlib import Path

import pytest

from money_console.application.errors import FileAccessError
from money_console.infrastructure.files import write_text_file


def test_write_replaces_the_whole_file(tmp_path: Path) -> None:
    path = tmp_path / "reporte.txt"
    path.write_text("contenido anterior más largo", encoding="utf-8")
    write_text_file(path, "ñ\r\n")
    assert path.read_bytes() == "ñ\r\n".encode()
    assert list(tmp_path.iterdir()) == [path]


def test_a_failed_write_keeps_the_previous_file(tmp_path: Path, monkeypatch) -> None:
    path = tmp_path / "reporte.txt"
    path.write_text("anterior", encoding="utf-8")

    def fail(*_args) -> None:
        raise PermissionError

    monkeypatch.setattr(Path, "replace", fail)
    with pytest.raises(FileAccessError, match=r"reporte\.txt"):
        write_text_file(path, "nuevo")
    assert path.read_text(encoding="utf-8") == "anterior"
    assert list(tmp_path.iterdir()) == [path]
    with pytest.raises(FileAccessError):
        write_text_file(tmp_path / "no existe" / "reporte.txt", "nuevo")
