from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.orm import Session

from money_console.domain.enums import AuditAction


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
            "entity_uuid": event.entity_uuid,
            "action": event.action.value,
            "occurred_at": occurred_at,
            "summary": event.summary,
        },
    )
