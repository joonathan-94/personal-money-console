from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from enum import StrEnum
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.orm import Session


class AuditAction(StrEnum):
    CREATE = "CREATE"
    UPDATE = "UPDATE"
    SOFT_DELETE = "SOFT_DELETE"
    RESTORE = "RESTORE"
    DEACTIVATE = "DEACTIVATE"
    ARCHIVE = "ARCHIVE"
    IMPORT = "IMPORT"
    RESTORE_BACKUP = "RESTORE_BACKUP"


@dataclass(frozen=True, slots=True)
class AuditEvent:
    entity_type: str
    action: AuditAction
    summary: str
    entity_id: int | None = None
    entity_uuid: UUID | None = None
    occurred_at: datetime | None = None


def record_audit_event(session: Session, event: AuditEvent) -> None:
    occurred_at = event.occurred_at or datetime.now(UTC)
    entity_uuid = str(event.entity_uuid) if event.entity_uuid is not None else None
    session.execute(
        text(
            """
            INSERT INTO audit_events (
                entity_type, entity_id, entity_uuid, action, occurred_at, summary
            )
            VALUES (
                :entity_type, :entity_id, :entity_uuid, :action, :occurred_at, :summary
            )
            """
        ),
        {
            "entity_type": event.entity_type,
            "entity_id": event.entity_id,
            "entity_uuid": entity_uuid,
            "action": event.action.value,
            "occurred_at": occurred_at,
            "summary": event.summary,
        },
    )
