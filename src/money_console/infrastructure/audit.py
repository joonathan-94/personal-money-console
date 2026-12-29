"""Writes the history of what the user does.

The values that change are taken from the session itself, so a repository only has to say
what happened.
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy import event as orm_event
from sqlalchemy import inspect, text
from sqlalchemy.orm import Session

from money_console.domain.enums import AuditAction, CurrencyUnit
from money_console.domain.money import Money
from money_console.infrastructure.models import Account, Base, Category

type Changes = dict[str, list[str | None] | None]

# Amounts, with the column of their currency.
_AMOUNTS: Mapping[str, str] = {
    "amount": "currency",
    "initial_balance": "currency",
    "planned_amount": "currency",
    "target_amount": "currency",
    "expected_income": "currency",
    "savings_target": "currency",
    "source_amount": "source_currency",
    "destination_amount": "destination_currency",
    "credit_limit": "currency",
}
# Kept as the name they had: an id would mean nothing after restoring a backup.
_REFERENCES: Mapping[str, type[Account | Category]] = {
    "account_id": Account,
    "from_account_id": Account,
    "to_account_id": Account,
    "category_id": Category,
}
_PLAIN = (
    "name",
    "description",
    "note",
    "account_type",
    "kakeibo_group",
    "kind",
    "frequency",
    "status",
    "occurred_on",
    "initial_balance_date",
    "target_date",
    "starts_on",
    "ends_on",
    "reviewed_on",
    "closing_day",
    "due_day",
    "minimum_percent",
    "installments",
)
# Personal reflections: the history says that they changed, never what they say.
_PRIVATE = ("summary", "what_worked", "what_to_improve", "savings_reflection")
TRACKED_FIELDS = (*_AMOUNTS, *_REFERENCES, *_PLAIN, *_PRIVATE)
_NOTES = "changes_to_record"


@dataclass(frozen=True, slots=True)
class AuditEvent:
    entity_type: str
    action: AuditAction
    summary: str
    entity_id: int | None = None
    entity_uuid: UUID | None = None
    occurred_at: datetime | None = None


def record_audit_event(session: Session, event: AuditEvent) -> None:
    record_audit_events(session, [event])


def record_audit_events(session: Session, events: Sequence[AuditEvent]) -> None:
    now = datetime.now(UTC)
    notes: dict[UUID, Changes] = session.info.get(_NOTES, {})
    changes = [notes.pop(event.entity_uuid, None) for event in events]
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
        [
            {
                "entity_type": event.entity_type,
                "entity_id": event.entity_id,
                "entity_uuid": event.entity_uuid,
                "action": event.action.value,
                "occurred_at": event.occurred_at or now,
                "summary": event.summary,
                "changes": json.dumps(changed, ensure_ascii=False) if changed else None,
            }
            for event, changed in zip(events, changes, strict=True)
        ],
    )


@orm_event.listens_for(Session, "before_flush")
def _note_changes(session: Session, _context: object, _instances: object) -> None:
    """Keep the values that are about to be replaced; after the flush they are gone."""
    notes: dict[UUID, Changes] = session.info.setdefault(_NOTES, {})
    for entity in session.dirty:
        _note(notes, entity, _replaced_values(session, entity))
    for entity in session.deleted:
        _note(notes, entity, _last_values(session, entity))


def _note(notes: dict[UUID, Changes], entity: Base, changes: Changes) -> None:
    uuid = getattr(entity, "uuid", None)
    if uuid is not None and changes:
        notes.setdefault(uuid, {}).update(changes)


def _tracked(entity: Base) -> list[str]:
    return [name for name in TRACKED_FIELDS if name in entity.__table__.columns]


def _replaced_values(session: Session, entity: Base) -> Changes:
    state = inspect(entity)
    changes: Changes = {}
    for name in _tracked(entity):
        history = state.attrs[name].history
        if not history.has_changes() or not history.deleted:
            continue
        before, after = history.deleted[0], history.added[0] if history.added else None
        if name in _PRIVATE:
            changes[name] = None
            continue
        old_unit = new_unit = None
        if name in _AMOUNTS:
            unit = state.attrs[_AMOUNTS[name]]
            new_unit = unit.value
            old_unit = unit.history.deleted[0] if unit.history.deleted else new_unit
        shown = [
            _shown(session, name, before, old_unit),
            _shown(session, name, after, new_unit),
        ]
        if shown[0] != shown[1]:
            changes[name] = shown
    return changes


def _last_values(session: Session, entity: Base) -> Changes:
    changes: Changes = {}
    for name in _tracked(entity):
        value = getattr(entity, name)
        if value is None or name in _PRIVATE:
            continue
        unit = getattr(entity, _AMOUNTS[name]) if name in _AMOUNTS else None
        changes[name] = [_shown(session, name, value, unit), None]
    return changes


def _shown(session: Session, name: str, value: object, unit: str | None) -> str | None:
    if value is None or value == "":
        return None
    if name in _REFERENCES:
        related = session.get(_REFERENCES[name], value)
        return related.name if related is not None else None
    if isinstance(value, Decimal):
        if unit is not None:
            return str(Money(value, CurrencyUnit(unit)))
        return f"{value.normalize():f}".replace(".", ",")
    return value.isoformat() if isinstance(value, date) else str(value)
