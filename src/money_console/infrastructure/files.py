from __future__ import annotations

import gzip
import os
import zlib
from collections.abc import Generator, Iterable, Sequence
from contextlib import closing, suppress
from io import TextIOWrapper
from pathlib import Path
from typing import BinaryIO

from money_console.application.errors import FileAccessError

GZIP_SUFFIX = ".gz"
_GZIP_START = b"\x1f\x8b"
_GZIP_LEVEL = 4  # Higher ones take much longer and save little.


def read_text_file(path: Path, *, encodings: Sequence[str] = ("utf-8-sig",)) -> str:
    """Decode the file, compressed or not, with the first encoding that fits it."""
    try:
        content = path.read_bytes()
    except OSError as exc:
        raise FileAccessError(
            f"No se pudo leer «{path.name}». Comprueba que exista y que tengas permiso."
        ) from exc
    if content.startswith(_GZIP_START):
        try:
            content = gzip.decompress(content)
        except (OSError, EOFError, zlib.error) as exc:
            raise FileAccessError(f"«{path.name}» está dañado y no se puede leer.") from exc
    for encoding in encodings:
        try:
            return content.decode(encoding)
        except UnicodeDecodeError:
            continue
    raise FileAccessError(f"«{path.name}» no es un archivo de texto compatible.")


def write_text_file(
    path: Path, text: str | Iterable[str], *, encoding: str = "utf-8", create_folder: bool = False
) -> None:
    """Write the whole file or leave the previous one untouched.

    The text may come in pieces, and a name ending in .gz compresses it.
    """
    temporary = path.with_name(f"{path.name}.tmp")
    try:
        if create_folder:
            path.parent.mkdir(parents=True, exist_ok=True)
        with temporary.open("wb") as file, closing(_pieces(text)) as pieces:
            _write(file, pieces, encoding, path.suffix)
            file.flush()
            os.fsync(file.fileno())  # A power cut must not leave an empty file in its place.
        temporary.replace(path)
    except BaseException as exc:
        with suppress(OSError):  # It may fail for the same reason as the write.
            temporary.unlink(missing_ok=True)
        if not isinstance(exc, OSError):
            raise
        raise FileAccessError(
            f"No se pudo guardar «{path.name}». Comprueba que la carpeta exista, que tengas "
            "permiso, que haya espacio y que el archivo no esté abierto en otro programa."
        ) from exc


def _pieces(text: str | Iterable[str]) -> Generator[str]:
    """Closing it also ends whatever writes the text, such as a query left halfway."""
    yield from [text] if isinstance(text, str) else text


def _write(file: BinaryIO, pieces: Iterable[str], encoding: str, suffix: str) -> None:
    raw = (
        gzip.GzipFile(filename="", mode="wb", fileobj=file, compresslevel=_GZIP_LEVEL)
        if suffix == GZIP_SUFFIX
        else file
    )
    writer = TextIOWrapper(raw, encoding=encoding, newline="")
    writer.writelines(pieces)
    writer.flush()
    writer.detach()
    if raw is not file:
        raw.close()  # Writes the end of the compressed data, not the end of the file.
