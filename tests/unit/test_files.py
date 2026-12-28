from __future__ import annotations

from io import TextIOWrapper
from pathlib import Path

import pytest

from money_console.application.errors import FileAccessError
from money_console.infrastructure import files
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

    monkeypatch.setattr(Path, "open", fail)
    monkeypatch.setattr(Path, "unlink", fail)
    with pytest.raises(FileAccessError, match="No se pudo guardar"):
        write_text_file(tmp_path / "datos.json", "nuevo")


def test_text_in_pieces_is_written_and_compressed(tmp_path: Path) -> None:
    pieces = ["año\n", "ñandú\r\n"] * 5000
    plain, small = tmp_path / "datos.json", tmp_path / "datos.json.gz"
    for path in (plain, small):
        write_text_file(path, iter(pieces))
        assert read_text_file(path) == "".join(pieces)
    assert small.stat().st_size < plain.stat().st_size / 10
    write_text_file(plain, iter(["ñ"]), encoding="utf-8-sig")
    assert plain.read_bytes() == b"\xef\xbb\xbf\xc3\xb1"

    small.write_bytes(small.read_bytes()[:-20])
    with pytest.raises(FileAccessError, match="dañado"):
        read_text_file(small)


@pytest.mark.parametrize("name", ["datos.json", "datos.json.gz"])
def test_a_text_that_fails_halfway_leaves_no_trace(tmp_path: Path, name: str) -> None:
    path = tmp_path / name
    path.write_bytes(b"anterior")
    is_closed = []

    def broken():
        try:
            yield "mitad"
            raise RuntimeError("Se cortó la conexión")
        finally:
            is_closed.append(True)

    with pytest.raises(RuntimeError):
        write_text_file(path, broken())
    assert (path.read_bytes(), list(tmp_path.iterdir()), is_closed) == (b"anterior", [path], [True])


def test_a_full_disk_ends_what_was_producing_the_text(tmp_path: Path, monkeypatch) -> None:
    """Otherwise the transaction of a backup would stay open."""
    is_closed = []

    def endless():
        try:
            while True:
                yield "x" * 10_000
        finally:
            is_closed.append(True)

    class FullDisk(TextIOWrapper):
        def writelines(self, pieces) -> None:
            next(iter(pieces))
            raise OSError(28, "No space left on device")

    monkeypatch.setattr(files, "TextIOWrapper", FullDisk)
    with pytest.raises(FileAccessError):
        write_text_file(tmp_path / "datos.json", endless())
    assert is_closed == [True]


def test_read_tries_the_encodings_in_order(tmp_path: Path) -> None:
    path = tmp_path / "cuentas.csv"
    for encoding in ("utf-8", "utf-8-sig", "cp1252"):
        path.write_bytes("Año;ñ".encode(encoding))
        assert read_text_file(path, encodings=("utf-8-sig", "cp1252")) == "Año;ñ"
    with pytest.raises(FileAccessError):
        read_text_file(path)
    with pytest.raises(FileAccessError):
        read_text_file(tmp_path / "no existe.csv")
