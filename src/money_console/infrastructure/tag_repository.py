from __future__ import annotations

from collections.abc import Sequence
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from money_console.domain.tag import Tag
from money_console.infrastructure.audit import AuditAction, AuditEvent, record_audit_event
from money_console.infrastructure.models import Tag as DBTag


class TagRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def save(self, tag: Tag, *, audit_action: AuditAction | None = None) -> Tag:
        db_tag = self._session.get(DBTag, tag.id) if tag.id else None
        now = datetime.now(UTC)

        if db_tag is None:
            db_tag = DBTag(
                uuid=tag.uuid,
                name=tag.name,
                is_active=tag.is_active,
                created_at=tag.created_at,
                updated_at=now,
            )
            self._session.add(db_tag)
            self._session.flush()
            tag = Tag(
                id=db_tag.id,
                uuid=db_tag.uuid,
                name=db_tag.name,
                is_active=db_tag.is_active,
                created_at=db_tag.created_at,
                updated_at=db_tag.updated_at,
            )
            record_audit_event(
                self._session,
                AuditEvent(
                    entity_type="Tag",
                    entity_id=tag.id,
                    entity_uuid=tag.uuid,
                    action=audit_action or AuditAction.CREATE,
                    summary=f"Created tag '{tag.name}'.",
                ),
            )
        else:
            db_tag.name = tag.name
            db_tag.is_active = tag.is_active
            db_tag.updated_at = now
            self._session.flush()
            object.__setattr__(tag, "updated_at", now)
            record_audit_event(
                self._session,
                AuditEvent(
                    entity_type="Tag",
                    entity_id=tag.id,
                    entity_uuid=tag.uuid,
                    action=audit_action or AuditAction.UPDATE,
                    summary=f"Updated tag '{tag.name}'.",
                ),
            )
        return tag

    def get_by_id(self, tag_id: int) -> Tag | None:
        db_tag = self._session.get(DBTag, tag_id)
        return self._to_domain(db_tag) if db_tag else None

    def get_by_name(self, name: str) -> Tag | None:
        normalized = name.strip().lower()
        stmt = select(DBTag).where(DBTag.name == normalized)
        db_tag = self._session.scalar(stmt)
        return self._to_domain(db_tag) if db_tag else None

    def list_all(self, *, active_only: bool = False) -> Sequence[Tag]:
        stmt = select(DBTag).order_by(DBTag.name)
        if active_only:
            stmt = stmt.where(DBTag.is_active)
        db_tags = self._session.scalars(stmt).all()
        return [self._to_domain(db) for db in db_tags]

    @staticmethod
    def _to_domain(db: DBTag) -> Tag:
        return Tag(
            id=db.id,
            uuid=db.uuid,
            name=db.name,
            is_active=db.is_active,
            created_at=db.created_at,
            updated_at=db.updated_at,
        )
