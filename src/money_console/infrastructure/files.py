from __future__ import annotations

from collections.abc import Sequence
from contextlib import suppress
from pathlib import Path

from money_console.application.errors import FileAccessError


def read_text_file(path: Path, *, encodings: Sequence[str] = ("utf-8-sig",)) -> str:
    """Decode the file with the first encoding that fits it."""
    try:
        content = path.read_bytes()
    except OSError as exc:
        raise FileAccessError(
            f"No se pudo leer «{path.name}». Comprueba que exista y que tengas permiso."
        ) from exc
    for encoding in encodings:
        try:
            return content.decode(encoding)
        except UnicodeDecodeError:
            continue
    raise FileAccessError(f"«{path.name}» no es un archivo de texto compatible.")


def write_text_file(
    path: Path, text: str, *, encoding: str = "utf-8", create_folder: bool = False
) -> None:
    """Write the whole file or leave the previous one untouched."""
    temporary = path.with_name(f"{path.name}.tmp")
    try:
        if create_folder:
            path.parent.mkdir(parents=True, exist_ok=True)
        temporary.write_text(text, encoding=encoding, newline="")
        temporary.replace(path)
    except OSError as exc:
        with suppress(OSError):  # It may fail for the same reason as the write.
            temporary.unlink(missing_ok=True)
        raise FileAccessError(
            f"No se pudo guardar «{path.name}». Comprueba que la carpeta exista, que tengas "
            "permiso y que el archivo no esté abierto en otro programa."
        ) from exc
