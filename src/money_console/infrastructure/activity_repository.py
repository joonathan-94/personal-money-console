"""Reads the history that `audit` writes."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Collection, Iterable, Mapping, Sequence
from uuid import UUID

from sqlalchemy import (
    ColumnElement,
    Select,
    Table,
    Text,
    and_,
    cast,
    exists,
    func,
    or_,
    select,
    union_all,
)
from sqlalchemy.orm import Session

from money_console.application.ports import ActivityFilter, ActivityRecord, FieldChange
from money_console.domain.enums import AuditAction
from money_console.infrastructure.audit import AMOUNTS, AUDITED, Values, compare_rows
from money_console.infrastructure.models import AuditEvent, Movement
from money_console.infrastructure.text_search import contains_words

# What people remember of something: what it was called, where it was and how much it was.
_SEARCHED = (
    "name",
    "description",
    "note",
    "tags",
    "category_id",
    "account_id",
    "from_account_id",
    "to_account_id",
    "goal_id",
    "item_id",
    "amount",
    "source_amount",
    "planned_amount",
    "target_amount",
)
_SEARCHED_TABLES = [
    entity.__table__
    for entity in AUDITED.values()
    if any(name in entity.__table__.c for name in _SEARCHED)
]
# The first versions kept only what changed, or nothing at all, and not what stayed the same.
_LACKS_VALUES = or_(
    # Besides a NULL, there is the null of JSON, which restoring a backup used to leave.
    func.jsonb_typeof(AuditEvent.changes).is_distinct_from("object"),
    and_(
        AuditEvent.action == AuditAction.UPDATE.value,
        ~AuditEvent.changes.path_exists("$.* ? (@[0] == @[1])"),
    ),
)


class ActivityRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def search(
        self, criteria: ActivityFilter, *, limit: int, offset: int = 0
    ) -> Sequence[ActivityRecord]:
        stmt = _apply_filter(select(AuditEvent, _LACKS_VALUES), criteria)
        if criteria.actions:
            stmt = stmt.where(AuditEvent.action.in_([action.value for action in criteria.actions]))
        stmt = stmt.order_by(AuditEvent.occurred_at.desc(), AuditEvent.id.desc())
        found = self._session.execute(stmt.limit(limit).offset(offset)).all()
        current = self._current_values(event for event, lacks_values in found if lacks_values)
        return [
            _to_record(event, current.get((event.entity_type, event.entity_id), {}))
            for event, _lacks_values in found
        ]

    def count_by_action(self, criteria: ActivityFilter) -> dict[AuditAction, int]:
        stmt = _apply_filter(select(AuditEvent.action, func.count()), criteria)
        rows = self._session.execute(stmt.group_by(AuditEvent.action))
        return {AuditAction(action): count for action, count in rows}

    def _current_values(self, events: Iterable[AuditEvent]) -> dict[tuple[str, int | None], Values]:
        """Return what the records of these events say now, if they still exist."""
        ids: defaultdict[str, set[int]] = defaultdict(set)
        for event in events:
            if event.entity_type in AUDITED and event.entity_id is not None:
                ids[event.entity_type].add(event.entity_id)
        found = {}
        for entity_type, wanted in ids.items():
            table = AUDITED[entity_type].__table__
            query = select(table).where(table.c.id.in_(wanted))
            rows = self._session.execute(query).mappings().all()
            values = compare_rows(self._session, table, [(row, row) for row in rows])
            found |= {
                (entity_type, row["id"]): said for row, said in zip(rows, values, strict=True)
            }
        return found


def _apply_filter[T: tuple](stmt: Select[T], criteria: ActivityFilter) -> Select[T]:
    if criteria.entity_id is not None:
        stmt = stmt.where(_is_about(criteria.entity_types, criteria.entity_id))
    elif criteria.entity_types:
        stmt = stmt.where(AuditEvent.entity_type.in_(criteria.entity_types))
    if criteria.since is not None:
        stmt = stmt.where(AuditEvent.occurred_at >= criteria.since)
    if criteria.search_text.strip():
        stmt = stmt.where(_mentions(criteria.search_text))
    # A transfer has an event of its own, so those of its two movements would repeat it.
    part_of_transfer = exists().where(
        AuditEvent.entity_type == "Movement",
        Movement.id == AuditEvent.entity_id,
        Movement.transfer_id.is_not(None),
    )
    return stmt.where(~part_of_transfer)


def _is_about(entity_types: Collection[str], entity_id: int) -> ColumnElement[bool]:
    own = and_(AuditEvent.entity_type.in_(entity_types), AuditEvent.entity_id == entity_id)
    if "Transfer" not in entity_types:
        return own
    # The fee is a movement apart, but it changes from the form of the transfer.
    fees = select(Movement.id).where(Movement.linked_transfer_id == entity_id)
    return or_(own, and_(AuditEvent.entity_type == "Movement", AuditEvent.entity_id.in_(fees)))


def _mentions(text: str) -> ColumnElement[bool]:
    """Look for a text in what is shown of an event."""
    text = text.replace(".", "")  # The dots of the thousands do not count.
    said = func.concat_ws(" ", *(AuditEvent.changes[name].astext for name in _SEARCHED))
    now = union_all(*(_find_now(table, text) for table in _SEARCHED_TABLES))
    return or_(
        contains_words(func.replace(said, ".", ""), text),
        and_(_LACKS_VALUES, AuditEvent.entity_uuid.in_(now)),
    )


def _find_now(table: Table, text: str) -> Select[tuple[UUID]]:
    """Find the records of a table by what they say now."""
    source, texts = table, []
    for name in _SEARCHED:
        if name not in table.c:
            continue
        column = table.c[name]
        for key in column.foreign_keys:
            parent = key.column.table.alias()
            source = source.outerjoin(parent, parent.c.id == column)
            column = parent.c.name
        if name in AMOUNTS:
            column = func.concat("$", func.replace(cast(column, Text), ".", ","))
        texts.append(column)
    said = func.replace(func.concat_ws(" ", *texts), ".", "")
    return select(table.c.uuid).select_from(source).where(contains_words(said, text))


def _to_record(event: AuditEvent, current: Values) -> ActivityRecord:
    own: Mapping[str, list[str | None] | None] = event.changes or {}
    return ActivityRecord(
        id=event.id,
        occurred_at=event.occurred_at,
        entity_type=event.entity_type,
        entity_id=event.entity_id,
        action=AuditAction(event.action),
        fields=tuple(
            FieldChange(name, *(pair or (None, None)), is_private=pair is None)
            for name, pair in (current | own).items()
        ),
        is_from_now=bool(current.keys() - own.keys()),
    )
