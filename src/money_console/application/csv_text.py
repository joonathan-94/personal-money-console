"""CSV text as spreadsheets use it in Chile: semicolons and decimal comma."""

from __future__ import annotations

import csv
import re
import unicodedata
from collections.abc import Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum
from io import StringIO
from itertools import batched, chain
from uuid import UUID

from money_console.application.errors import ImportValidationError

_FORMULA = re.compile(r"'*[=+\-@\t\r]")
_NUMBER = re.compile(r"-?\d+([.,]\d+)?")
_AMBIGUOUS_NUMBER = re.compile(r"-?\d{1,3}\.\d{3}")
_DATE_FORMATS = ("%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y")
MAX_AMOUNT = Decimal(10) ** 14
ROWS_PER_PIECE = 1000


class CellError(ValueError):
    """A cell that cannot be understood; the text explains how to fix it."""


def plain_number(value: Decimal) -> str:
    """Exact digits without the padding zeros the database adds."""
    text = f"{value:f}"
    return text.rstrip("0").rstrip(".") if "." in text else text


def format_number(value: Decimal) -> str:
    return plain_number(value).replace(".", ",")


def escape_text(text: str) -> str:
    """Keep a spreadsheet from running a text typed by the user as a formula."""
    return f"'{text}" if _FORMULA.match(text) else text


def unescape_text(text: str) -> str:
    """Undo escape_text(), so exported texts come back unchanged."""
    return text[1:] if text.startswith("'") and _FORMULA.match(text) else text


def write_table(header: Sequence[str], rows: Iterable[Sequence[str]]) -> Iterator[str]:
    """Yield the text in pieces, so a long table is never whole in memory."""
    for piece in batched(chain([header], rows), ROWS_PER_PIECE):
        buffer = StringIO()
        csv.writer(buffer, delimiter=";").writerows(piece)
        yield buffer.getvalue()


def join_list(values: Iterable[str]) -> str:
    """Put several texts in one cell, quoting the ones that contain a comma."""
    buffer = StringIO()
    csv.writer(buffer, lineterminator="").writerow(list(values))
    return buffer.getvalue()


def normalize(text: str) -> str:
    """Ignore case, accents and surrounding spaces when comparing words."""
    decomposed = unicodedata.normalize("NFKD", text.strip().casefold())
    return "".join(char for char in decomposed if not unicodedata.combining(char))


@dataclass(frozen=True, slots=True)
class Row:
    """A row with the number a spreadsheet shows for it."""

    number: int
    cells: Mapping[str, str]

    def text(self, column: str) -> str:
        return unescape_text(self.cells.get(column, "").strip())

    def required(self, column: str) -> str:
        text = self.text(column)
        if not text:
            raise CellError(f"Falta el valor de «{column}».")
        return text

    def uuid(self, column: str) -> UUID | None:
        text = self.text(column)
        if not text:
            return None
        try:
            return UUID(text)
        except ValueError as exc:
            raise CellError(f"«{text}» no es un identificador válido en «{column}».") from exc

    def date(self, column: str) -> date:
        text = self.required(column)
        for date_format in _DATE_FORMATS:
            try:
                return datetime.strptime(text, date_format).date()
            except ValueError:
                continue
        raise CellError(f"«{text}» no es una fecha válida. Usa el formato 2026-01-31.")

    def number_value(self, column: str) -> Decimal:
        text = self.required(column)
        # «1.500» could be one and a half or fifteen hundred: guessing would corrupt amounts.
        if not _NUMBER.fullmatch(text) or _AMBIGUOUS_NUMBER.fullmatch(text):
            raise CellError(
                f"«{text}» no es un número válido en «{column}». "
                "Escríbelo sin separador de miles y con coma para los decimales: 1500,75."
            )
        value = Decimal(text.replace(",", "."))
        if abs(value) >= MAX_AMOUNT:
            raise CellError(f"El número de «{column}» es demasiado grande.")
        return value

    def choice[T: StrEnum](self, column: str, labels: Mapping[T, str]) -> T:
        """Accept the Spanish label or the internal code."""
        text = self.required(column)
        wanted = normalize(text)
        for value, label in labels.items():
            if wanted in (normalize(label), normalize(value.value)):
                return value
        options = ", ".join(labels.values())
        raise CellError(f"«{text}» no es válido en «{column}». Opciones: {options}.")

    def flag(self, column: str) -> bool:
        text = self.text(column)
        if normalize(text) in ("", "si"):
            return True
        if normalize(text) == "no":
            return False
        raise CellError(f"«{text}» no es válido en «{column}». Escribe sí o no.")

    def list(self, column: str) -> tuple[str, ...]:
        text = self.text(column)
        values = next(csv.reader([text], skipinitialspace=True), []) if text else []
        return tuple(value.strip() for value in values if value.strip())


def read_table(text: str, required: Sequence[str], optional: Sequence[str]) -> list[Row]:
    """Split the text in rows, checking the columns but not their values."""
    if "\0" in text:
        raise ImportValidationError("El archivo no es un CSV de texto.")
    first_line = text.partition("\n")[0]
    reader = csv.reader(
        StringIO(text, newline=""), delimiter=";" if ";" in first_line else ",", strict=True
    )
    try:
        records = list(reader)
    except csv.Error as exc:
        raise ImportValidationError(
            f"El archivo no es un CSV válido. Revisa las comillas cerca de la línea "
            f"{reader.line_num}."
        ) from exc

    known = {normalize(column): column for column in (*required, *optional)}
    header = [normalize(cell) for cell in records[0]] if records else []
    while header and not header[-1]:
        header.pop()
    if missing := [column for column in required if normalize(column) not in header]:
        raise ImportValidationError(
            f"Faltan columnas en la primera fila: {', '.join(missing)}. "
            "Exporta un archivo desde la aplicación para usarlo como plantilla."
        )
    if unknown := [cell for cell in header if cell not in known]:
        raise ImportValidationError(f"Columnas desconocidas: {', '.join(unknown) or 'sin nombre'}.")
    if len(set(header)) != len(header):
        raise ImportValidationError("Hay columnas repetidas en la primera fila.")

    columns = [known[cell] for cell in header]
    rows = []
    for number, record in enumerate(records[1:], start=2):
        if not any(cell.strip() for cell in record):
            continue
        if any(cell.strip() for cell in record[len(columns) :]):
            raise ImportValidationError(
                f"La fila {number} tiene más valores que columnas. "
                "Escribe entre comillas los textos que contengan el separador."
            )
        rows.append(Row(number, dict(zip(columns, record, strict=False))))
    return rows
