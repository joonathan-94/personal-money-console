"""Reads and replaces every table, using UUIDs instead of internal ids as references."""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Callable
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import (
    BigInteger,
    Boolean,
    Column,
    Date,
    DateTime,
    Numeric,
    String,
    Table,
    func,
    insert,
    select,
    text,
)
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from money_console.application.errors import ApplicationError, ImportValidationError
from money_console.application.ports import BackupTables
from money_console.domain.enums import AuditAction, MovementKind
from money_console.infrastructure.audit import AuditEvent, record_audit_event
from money_console.infrastructure.models import Base

# Parents go before the tables that refer to them.
TABLES: tuple[Table, ...] = tuple(
    Base.metadata.tables[name]
    for name in (
        "accounts",
        "categories",
        "tags",
        "exchange_rates",
        "transfers",
        "movements",
        "movement_tags",
        "budgets",
        "savings_goals",
        "goal_allocations",
        "kakeibo_reviews",
        "audit_events",
    )
)
LOCK_TIMEOUT = "10s"
_DECIMAL = re.compile(r"-?\d+(\.\d+)?")


def _referred_table(column: Column[Any]) -> str | None:
    return next((key.column.table.name for key in column.foreign_keys), None)


def _field_name(column: Column[Any]) -> str:
    return f"{column.name.removesuffix('_id')}_uuid" if column.foreign_keys else column.name


def _exported_columns(table: Table) -> list[Column[Any]]:
    """Every column except internal ids, which mean nothing in another database."""
    return [
        column
        for column in table.columns
        if column.foreign_keys or not isinstance(column.type, BigInteger)
    ]


class BackupRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def dump(self) -> dict[str, list[dict[str, Any]]]:
        uuids: dict[str, dict[int, str]] = {}
        result: dict[str, list[dict[str, Any]]] = {}
        for table in TABLES:
            columns = _exported_columns(table)
            names = [_field_name(column) for column in columns]
            is_parent = "uuid" in table.columns
            # Keeping the order also keeps which of two equal rates is the latest.
            records = self._session.execute(
                select(*([table.c.id] if is_parent else ()), *columns).order_by(
                    *table.primary_key.columns
                )
            ).all()
            # Going by columns finds out how to convert each one only once.
            cells = list(zip(*records, strict=True))
            ids = cells.pop(0) if is_parent and records else ()
            if cells:
                cells = [
                    [None if value is None else convert(value) for value in values]
                    for convert, values in zip(
                        [_converter(column, uuids) for column in columns], cells, strict=True
                    )
                ]
            rows = [dict(zip(names, values, strict=True)) for values in zip(*cells, strict=True)]
            if is_parent:
                uuids[table.name] = {
                    row_id: row["uuid"] for row_id, row in zip(ids, rows, strict=True)
                }
            result[table.name] = rows
        return result

    def validate(self, tables: BackupTables) -> None:
        _parse_tables(tables)

    def lock(self, *, exclusive: bool) -> None:
        mode = "ACCESS EXCLUSIVE" if exclusive else "SHARE"
        names = ", ".join(table.name for table in TABLES)
        try:
            self._session.execute(text(f"SET LOCAL lock_timeout = '{LOCK_TIMEOUT}'"))
            self._session.execute(text(f"LOCK TABLE {names} IN {mode} MODE"))
        except OperationalError as exc:
            if getattr(exc.orig, "sqlstate", None) not in ("55P03", "40P01"):
                raise
            raise ApplicationError(
                "Otro programa está usando los datos. Ciérralo e inténtalo de nuevo."
            ) from exc

    def replace_all(self, tables: BackupTables) -> None:
        parsed = _parse_tables(tables)
        names = ", ".join(table.name for table in TABLES)
        self._session.execute(text(f"TRUNCATE {names} RESTART IDENTITY"))
        # Entities loaded earlier would otherwise hide the new rows that reuse their ids.
        self._session.expunge_all()

        ids: dict[UUID, int] = {}
        for table in TABLES:
            rows = parsed[table.name]
            if not rows:
                continue
            values = []
            for number, row in enumerate(rows, start=1):
                record = {
                    column.name: ids[row[_field_name(column)]]
                    if column.foreign_keys and row[_field_name(column)] is not None
                    else row[_field_name(column)]
                    for column in _exported_columns(table)
                }
                if "id" in table.columns:
                    record["id"] = number
                if table.name == "audit_events":
                    record["entity_id"] = ids.get(row["entity_uuid"])
                values.append(record)
                if "uuid" in table.columns:
                    ids[row["uuid"]] = number
            self._session.execute(insert(table), values)
            if "id" in table.columns:
                sequence = func.pg_get_serial_sequence(table.name, "id")
                self._session.execute(select(func.setval(sequence, len(rows))))
        record_audit_event(
            self._session,
            AuditEvent(
                entity_type="Backup",
                entity_uuid=uuid4(),
                action=AuditAction.RESTORE_BACKUP,
                summary=f"Restored a backup with {len(parsed['movements'])} movements.",
            ),
        )


def _converter(column: Column[Any], uuids: dict[str, dict[int, str]]) -> Callable[[Any], Any]:
    """Return how to write the values of a column as JSON."""
    parent = _referred_table(column)
    if parent is not None:
        return uuids[parent].__getitem__
    if isinstance(column.type, PGUUID):
        return str
    if isinstance(column.type, Numeric):
        return "{:f}".format
    if isinstance(column.type, DateTime):
        return lambda moment: moment.astimezone(UTC).isoformat()
    if isinstance(column.type, Date):
        return date.isoformat
    return lambda value: value


def _parse_tables(tables: BackupTables) -> dict[str, list[dict[str, Any]]]:
    """Convert and check every value; the database enforces the remaining rules."""
    if set(tables) != {table.name for table in TABLES}:
        raise ImportValidationError("El respaldo no contiene todas las secciones esperadas.")
    known: dict[str, set[UUID]] = {}
    result: dict[str, list[dict[str, Any]]] = {}
    for table in TABLES:
        fields = {_field_name(column): column for column in _exported_columns(table)}
        rows = []
        for number, row in enumerate(tables[table.name], start=1):
            if row.keys() != fields.keys():
                raise _invalid(table.name, number, "tiene campos que faltan o sobran")
            parsed = {}
            for name, column in fields.items():
                try:
                    parsed[name] = _from_json(row[name], column)
                except (TypeError, ValueError, ArithmeticError) as exc:
                    raise _invalid(table.name, number, f"tiene un valor inválido: {name}") from exc
                parent = _referred_table(column)
                if (
                    parent is not None
                    and parsed[name] is not None
                    and (parsed[name] not in known[parent])
                ):
                    raise _invalid(table.name, number, f"apunta a un dato que no existe: {name}")
            rows.append(parsed)
        if "uuid" in fields:
            known[table.name] = {row["uuid"] for row in rows}
            if len(known[table.name]) != len(rows):
                raise ImportValidationError(f"El respaldo tiene datos repetidos en {table.name}.")
        result[table.name] = rows
    _check_consistency(result)
    return result


def _check_consistency(tables: BackupTables) -> None:
    """Check the rules between tables that the database cannot express."""
    currencies = {account["uuid"]: account["currency"] for account in tables["accounts"]}
    legs: Counter[UUID] = Counter()
    for number, movement in enumerate(tables["movements"], start=1):
        if movement["currency"] != currencies[movement["account_uuid"]]:
            raise _invalid("movements", number, "no usa la moneda de su cuenta")
        if movement["kind"] in (MovementKind.TRANSFER_OUT, MovementKind.TRANSFER_IN):
            legs[movement["transfer_uuid"]] += 1
    for number, transfer in enumerate(tables["transfers"], start=1):
        if legs[transfer["uuid"]] != 2:
            raise _invalid("transfers", number, "no tiene sus dos movimientos")


def _invalid(table: str, number: int, problem: str) -> ImportValidationError:
    return ImportValidationError(f"Respaldo inválido: el elemento {number} de {table} {problem}.")


def _from_json(value: Any, column: Column[Any]) -> Any:
    if value is None:
        if column.nullable:
            return None
        raise ValueError(column.name)
    if isinstance(column.type, Boolean):
        if not isinstance(value, bool):
            raise TypeError(column.name)
        return value
    if not isinstance(value, str):
        raise TypeError(column.name)
    if column.foreign_keys or isinstance(column.type, PGUUID):
        return UUID(value)
    if isinstance(column.type, Numeric):
        if not _DECIMAL.fullmatch(value):
            raise ValueError(column.name)
        number = Decimal(value)
        precision, scale = column.type.precision, column.type.scale
        if abs(number) >= Decimal(10) ** (precision - scale) or number != round(number, scale):
            raise ValueError(column.name)
        return number
    if isinstance(column.type, DateTime):
        moment = datetime.fromisoformat(value)
        if moment.tzinfo is None:
            raise ValueError(column.name)
        return moment
    if isinstance(column.type, Date):
        return date.fromisoformat(value)
    # String is the base of Text, which has no length.
    if isinstance(column.type, String) and column.type.length and len(value) > column.type.length:
        raise ValueError(column.name)
    if "\0" in value:
        raise ValueError(column.name)
    return value
