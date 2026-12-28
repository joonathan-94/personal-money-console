from __future__ import annotations

from pathlib import Path

import pytest

from money_console.application.errors import FileAccessError
from money_console.infrastructure.files import read_text_file, write_text_file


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


def test_a_failed_cleanup_does_not_hide_the_reason(tmp_path: Path, monkeypatch) -> None:
    def fail(*_args, **_kwargs) -> None:
        raise NotADirectoryError

    monkeypatch.setattr(Path, "write_text", fail)
    monkeypatch.setattr(Path, "unlink", fail)
    with pytest.raises(FileAccessError, match="No se pudo guardar"):
        write_text_file(tmp_path / "datos.json", "nuevo")


def test_read_tries_the_encodings_in_order(tmp_path: Path) -> None:
    path = tmp_path / "cuentas.csv"
    for encoding in ("utf-8", "utf-8-sig", "cp1252"):
        path.write_bytes("Año;ñ".encode(encoding))
        assert read_text_file(path, encodings=("utf-8-sig", "cp1252")) == "Año;ñ"
    with pytest.raises(FileAccessError):
        read_text_file(path)
    with pytest.raises(FileAccessError):
        read_text_file(tmp_path / "no existe.csv")
