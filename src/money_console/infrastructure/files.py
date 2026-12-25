from __future__ import annotations

from pathlib import Path

from money_console.application.errors import FileAccessError


def write_text_file(path: Path, text: str, *, encoding: str = "utf-8") -> None:
    """Write the whole file or leave the previous one untouched."""
    temporary = path.with_name(f"{path.name}.tmp")
    try:
        temporary.write_text(text, encoding=encoding, newline="")
        temporary.replace(path)
    except OSError as exc:
        temporary.unlink(missing_ok=True)
        raise FileAccessError(
            f"No se pudo guardar «{path.name}». Comprueba que la carpeta exista, que tengas "
            "permiso y que el archivo no esté abierto en otro programa."
        ) from exc
