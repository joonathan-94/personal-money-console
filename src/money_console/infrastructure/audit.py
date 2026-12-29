"""Writes the history of what the user does.

The values are taken from the session itself, so a repository only has to say what happened.
Every event keeps the whole record, before and after: it can be read by itself, even if the
record changes again or is deleted.
"""

from __future__ import annotations

import json
from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import NamedTuple
from uuid import UUID

from sqlalchemy import Table, inspect, null, select, text
from sqlalchemy import event as orm_event
from sqlalchemy.orm import Session

from money_console.domain.enums import AuditAction, CurrencyUnit, MovementKind
from money_console.domain.money import Money
from money_console.infrastructure.models import Base

type Row = Mapping[str, object]
# The text of each field before and after, or nothing when it is private.
type Values = dict[str, list[str | None] | None]

# Amounts, with the column of their currency.
AMOUNTS: Mapping[str, str] = {
    "amount": "currency",
    "initial_balance": "currency",
    "planned_amount": "currency",
    "closed_actual_amount": "currency",
    "target_amount": "currency",
    "expected_income": "currency",
    "savings_target": "currency",
    "credit_limit": "currency",
    "source_amount": "source_currency",
    "destination_amount": "destination_currency",
}
# Personal reflections: the history says that they changed, never what they say.
_PRIVATE = frozenset({"summary", "what_worked", "what_to_improve", "savings_reflection"})
# What would not tell anything new to the user.
_LEFT_OUT = frozenset(
    {"id", "uuid", "movement_id", "transfer_id", "linked_transfer_id", "exchange_rate_id"}
    # The moment and the action of the event already say these.
    | {"created_at", "updated_at", "deleted_at", "fetched_at", "resumed_on"}
    # And these are seen in the amounts, the type, the scope or the source.
    | {"currency", "source_currency", "destination_currency", "nature", "scope_type", "is_manual"}
)
TAGS = "tags"  # Of a movement; they are in a table of their own.
_NOTES = "values_to_record"


def _fields_of(table: Table) -> list[str]:
    return [column.name for column in table.columns if column.name not in _LEFT_OUT]


# The records that have a history are the ones that keep their identity in a backup.
AUDITED = {
    mapper.class_.__name__: mapper.class_
    for mapper in Base.registry.mappers
    if "uuid" in mapper.local_table.columns
}
TRACKED_FIELDS = frozenset(
    {TAGS, *(name for entity in AUDITED.values() for name in _fields_of(entity.__table__))}
)


@dataclass(frozen=True, slots=True)
class AuditEvent:
    entity_type: str
    action: AuditAction
    summary: str
    entity_id: int | None = None
    entity_uuid: UUID | None = None
    occurred_at: datetime | None = None
    values: Values = field(default_factory=dict)
    """What the session does not see: other tables, or rows inserted without an entity."""


class _Note(NamedTuple):
    """What a flush did to a record, until its event is written."""

    values: Values
    is_change: bool


def record_audit_event(session: Session, event: AuditEvent) -> None:
    record_audit_events(session, [event])


def record_audit_events(session: Session, events: Sequence[AuditEvent]) -> None:
    """Write what happened, except the updates that left everything as it was."""
    now = datetime.now(UTC)
    notes: dict[UUID, _Note] = session.info.get(_NOTES, {})
    rows = []
    for event in events:
        note = notes.pop(event.entity_uuid, _Note({}, is_change=True))
        if event.action is AuditAction.UPDATE and not (note.is_change or _differ(event.values)):
            continue
        values = note.values | event.values
        rows.append(
            {
                "entity_type": event.entity_type,
                "entity_id": event.entity_id,
                "entity_uuid": event.entity_uuid,
                "action": event.action.value,
                "occurred_at": event.occurred_at or now,
                "summary": event.summary,
                "changes": json.dumps(values, ensure_ascii=False) if values else None,
            }
        )
    if rows:
        session.execute(
            text(
                """
                INSERT INTO audit_events (
                    entity_type, entity_id, entity_uuid, action, occurred_at, summary, changes
                )
                VALUES (
                    :entity_type, :entity_id, :entity_uuid, :action, :occurred_at, :summary,
                    CAST(:changes AS jsonb)
                )
                """
            ),
            rows,
        )


def compare_rows(
    session: Session, table: Table, pairs: Sequence[tuple[Row | None, Row | None]]
) -> list[Values]:
    """Return every field before and after, as a person would read it.

    A row is missing when the record did not exist yet, or does not exist any more.
    """
    rows = [row for pair in pairs for row in pair if row is not None]
    reader = _Reader(session, table, rows)
    return [reader.compare(before, after) for before, after in pairs]


def _differ(values: Values) -> bool:
    return any(pair is None or pair[0] != pair[1] for pair in values.values())


@orm_event.listens_for(Session, "before_flush")
def _note_values(session: Session, _context: object, _instances: object) -> None:
    """Keep what is about to be written: after the flush, the old values are gone."""
    notes: dict[UUID, _Note] = session.info.setdefault(_NOTES, {})
    for entity in (*session.new, *session.dirty, *session.deleted):
        table = entity.__table__
        if type(entity).__name__ not in AUDITED:
            continue
        attributes = inspect(entity).attrs
        now = {column.name: getattr(entity, column.name) for column in table.columns}
        changed = {
            name: history
            for name in now
            # Every save touches the time of the last change, even if there was none.
            if name != "updated_at" and (history := attributes[name].history).has_changes()
        }
        old = {name: history.deleted[0] for name, history in changed.items() if history.deleted}
        before = None if entity in session.new else now | old
        after = None if entity in session.deleted else now
        is_change = before is None or after is None or bool(changed)
        (values,) = compare_rows(session, table, [(before, after)])
        notes[entity.uuid] = _Note(values, is_change)


class _Related(NamedTuple):
    """What an event says about a record that another one points to.

    An id would mean nothing after restoring a backup.
    """

    name: str
    currency: str | None


class _Reader:
    """Turns the columns of some rows of a table into texts."""

    def __init__(self, session: Session, table: Table, rows: Sequence[Row]) -> None:
        self._fields = _fields_of(table)
        self._parents: dict[str, Table] = {
            name: key.column.table
            for name in self._fields
            for key in table.columns[name].foreign_keys
        }
        ids: defaultdict[Table, set[object]] = defaultdict(set)
        for name, parent in self._parents.items():
            ids[parent].update(row[name] for row in rows)
        self._related = {
            parent: _find_related(session, parent, wanted - {None})
            for parent, wanted in ids.items()
        }

    def compare(self, before: Row | None, after: Row | None) -> Values:
        values: Values = {}
        for name in self._fields:
            if name in _PRIVATE:
                if before is not None and after is not None and before[name] != after[name]:
                    values[name] = None
                continue
            pair = [None if row is None else self._read(name, row) for row in (before, after)]
            if pair != [None, None]:
                values[name] = pair
        return values

    def _read(self, name: str, row: Row) -> str | None:
        value = row[name]
        if value is None or value == "":
            return None
        if name in self._parents:
            parent = self._parent_of(name, row)
            return parent.name if parent is not None else None
        if name in AMOUNTS:
            return str(Money(value, CurrencyUnit(self._currency_of(name, row))))
        if name == "direction" and "kind" in row and row["kind"] != MovementKind.ADJUSTMENT.value:
            return None  # An income always adds and an expense always subtracts.
        if isinstance(value, Decimal):
            return f"{value.normalize():f}".replace(".", ",")
        return value.isoformat() if isinstance(value, date) else str(value)

    def _parent_of(self, name: str, row: Row) -> _Related | None:
        return self._related[self._parents[name]].get(row[name])

    def _currency_of(self, name: str, row: Row) -> str:
        column = AMOUNTS[name]
        # What is set aside for a goal is in the currency of the goal.
        return row[column] if column in row else self._parent_of("goal_id", row).currency


def _find_related(session: Session, table: Table, ids: set[object]) -> dict[object, _Related]:
    if not ids:
        return {}
    currency = table.columns.get("currency", null())
    query = select(table.c.id, table.c.name, currency).where(table.c.id.in_(ids))
    return {row_id: _Related(name, unit) for row_id, name, unit in session.execute(query)}
