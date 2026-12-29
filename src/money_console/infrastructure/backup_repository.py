"""Reads and replaces every table, using UUIDs instead of internal ids as references."""

from __future__ import annotations

import json
import re
from collections import Counter
from collections.abc import Callable, Iterable, Iterator, Sequence
from datetime import UTC, date, datetime
from decimal import Decimal
from functools import partial
from itertools import batched
from typing import Any, NamedTuple
from uuid import UUID, uuid4

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    Column,
    ColumnElement,
    Date,
    DateTime,
    FromClause,
    Numeric,
    Select,
    SmallInteger,
    String,
    Table,
    Text,
    bindparam,
    cast,
    func,
    insert,
    literal_column,
    select,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Session
from sqlalchemy.types import TypeEngine

from money_console.application.errors import ImportValidationError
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
        "recurring_items",
        "recurring_dates",
        "monthly_plans",
        "audit_events",
    )
)
ROWS_PER_READ = 2000
ROWS_PER_WRITE = 5000
_MOMENT_FORMAT = 'YYYY-MM-DD"T"HH24:MI:SS.US"+00:00"'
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

    def freeze(self) -> None:
        # A snapshot lets the user keep saving while a long backup is being written.
        self._session.connection(execution_options={"isolation_level": "REPEATABLE READ"})
        self._remove_time_limit()

    def lock(self) -> None:
        self._remove_time_limit()
        names = ", ".join(table.name for table in TABLES)
        self._session.execute(text(f"LOCK TABLE {names} IN ACCESS EXCLUSIVE MODE"))

    def _remove_time_limit(self) -> None:
        """Until the transaction ends: moving all the data takes as long as it takes."""
        self._session.execute(text("SET LOCAL statement_timeout = 0"))

    def last_change(self) -> str | None:
        # Every write records an event, so there is no need to compare the data itself.
        events, moment, has_accounts = self._session.execute(
            text(
                "SELECT count(*), max(occurred_at), EXISTS (SELECT FROM accounts) FROM audit_events"
            )
        ).one()
        if not events and not has_accounts:
            return None
        return f"{events} {moment.astimezone(UTC).isoformat() if moment else ''}".strip()

    def export_rows(self) -> Iterator[tuple[str, Iterable[str]]]:
        for table in TABLES:
            statement = _select_as_json(table).execution_options(yield_per=ROWS_PER_READ)
            yield table.name, self._session.scalars(statement)

    def parse(self, tables: BackupTables) -> BackupTables:
        return _parse_tables(tables)

    def replace_all(self, tables: BackupTables) -> None:
        names = ", ".join(table.name for table in TABLES)
        self._session.execute(text(f"TRUNCATE {names} RESTART IDENTITY"))
        # Entities loaded earlier would otherwise hide the new rows that reuse their ids.
        self._session.expunge_all()

        ids: dict[UUID, int] = {}
        for table in TABLES:
            rows = tables[table.name]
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
            self._insert(table, values)
            if "id" in table.columns:
                sequence = func.pg_get_serial_sequence(table.name, "id")
                self._session.execute(select(func.setval(sequence, len(rows))))
        record_audit_event(
            self._session,
            AuditEvent(
                entity_type="Backup",
                entity_uuid=uuid4(),
                action=AuditAction.RESTORE_BACKUP,
                summary=f"Restored a backup with {len(tables['movements'])} movements.",
            ),
        )

    def _insert(self, table: Table, rows: Sequence[dict[str, Any]]) -> None:
        """Let PostgreSQL turn blocks of JSON into rows, much faster than one INSERT for each."""
        names = list(rows[0])
        source = func.json_populate_recordset(
            literal_column(f"NULL::{table.name}"), cast(bindparam("block", type_=Text), JSON)
        ).table_valued(*names)
        statement = insert(table).from_select(names, select(source))
        for block in batched(rows, ROWS_PER_WRITE):
            self._session.execute(statement, {"block": json.dumps(block, default=str)})


def _select_as_json(table: Table) -> Select[tuple[str]]:
    """Let PostgreSQL write the rows, which is faster and leaves the window responsive."""
    source: FromClause = table
    fields: list[Any] = []
    for column in _exported_columns(table):
        value: ColumnElement[Any] = column
        if (parent_name := _referred_table(column)) is not None:
            parent = Base.metadata.tables[parent_name].alias()
            source = source.outerjoin(parent, column == parent.c.id)
            value = parent.c.uuid
        elif isinstance(column.type, Numeric):
            value = cast(column, Text)  # A JSON number could lose digits when it is read.
        elif isinstance(column.type, DateTime):
            value = func.to_char(func.timezone("UTC", column), _MOMENT_FORMAT)
        fields += [_field_name(column), value]
    # The order also keeps which of two equal rates is the latest.
    return (
        select(cast(func.json_build_object(*fields), Text))
        .select_from(source)
        .order_by(*table.primary_key.columns)
    )


def _parse_tables(tables: BackupTables) -> dict[str, list[dict[str, Any]]]:
    """Convert and check every value; the database enforces the remaining rules."""
    if set(tables) != {table.name for table in TABLES}:
        raise ImportValidationError("El respaldo no contiene todas las secciones esperadas.")
    known: dict[str, set[UUID]] = {}
    result: dict[str, list[dict[str, Any]]] = {}
    for table in TABLES:
        fields = {_field_name(column): _field_of(column) for column in _exported_columns(table)}
        rows = []
        for number, row in enumerate(tables[table.name], start=1):
            if row.keys() != fields.keys():
                raise _invalid(table.name, number, "tiene campos que faltan o sobran")
            parsed = {}
            for name, field in fields.items():
                try:
                    value = parsed[name] = field.read(row[name])
                except (TypeError, ValueError, ArithmeticError) as exc:
                    raise _invalid(table.name, number, f"tiene un valor inválido: {name}") from exc
                if field.parent and value is not None and value not in known[field.parent]:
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
    for number, item in enumerate(tables["recurring_items"], start=1):
        if item["currency"] != currencies[item["account_uuid"]]:
            raise _invalid("recurring_items", number, "no usa la moneda de su cuenta")


def _invalid(table: str, number: int, problem: str) -> ImportValidationError:
    return ImportValidationError(f"Respaldo inválido: el elemento {number} de {table} {problem}.")


def _parse_changes(value: dict[str, Any]) -> dict[str, Any]:
    """Check the values of each field before and after; none when it is private."""
    for values in value.values():
        if values is not None and not (
            isinstance(values, list)
            and len(values) == 2
            and all(text is None or isinstance(text, str) for text in values)
        ):
            raise TypeError("changes")
    return value


class _Field(NamedTuple):
    """How to read the values of a column."""

    expected: type
    convert: Callable[[Any], Any]
    is_nullable: bool
    parent: str | None

    def read(self, value: Any) -> Any:
        if value is None and self.is_nullable:
            return None
        # A bool is an int too, so it is not enough to ask whether it is an instance.
        if type(value) is not self.expected:
            raise TypeError(value)
        return self.convert(value)


def _field_of(column: Column[Any]) -> _Field:
    kind = column.type
    expected: type = str  # References travel as text, like everything without a type in JSON.
    convert: Callable[[Any], Any]
    if column.foreign_keys or isinstance(kind, PGUUID):
        convert = UUID
    elif isinstance(kind, JSONB):
        expected, convert = dict, _parse_changes
    elif isinstance(kind, Boolean):
        expected, convert = bool, bool
    elif isinstance(kind, SmallInteger):
        expected, convert = int, int
    elif isinstance(kind, Numeric):
        convert = partial(_parse_number, kind=kind)
    elif isinstance(kind, DateTime):
        convert = _parse_moment
    elif isinstance(kind, Date):
        convert = date.fromisoformat
    else:
        convert = partial(_parse_text, kind=kind)
    return _Field(expected, convert, bool(column.nullable), _referred_table(column))


def _parse_number(value: str, kind: Numeric) -> Decimal:
    if not _DECIMAL.fullmatch(value):
        raise ValueError(value)
    number = Decimal(value)
    if abs(number) >= Decimal(10) ** (kind.precision - kind.scale) or number != round(
        number, kind.scale
    ):
        raise ValueError(value)
    return number


def _parse_moment(value: str) -> datetime:
    moment = datetime.fromisoformat(value)
    if moment.tzinfo is None:
        raise ValueError(value)
    return moment


def _parse_text(value: str, kind: TypeEngine[Any]) -> str:
    # String is the base of Text, which has no length.
    if isinstance(kind, String) and kind.length and len(value) > kind.length:
        raise ValueError(kind)
    if "\0" in value:
        raise ValueError(kind)
    return value
