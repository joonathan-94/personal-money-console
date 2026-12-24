from __future__ import annotations

from collections.abc import Sequence
from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from money_console.domain.category import Category
from money_console.infrastructure.audit import AuditAction, AuditEvent, record_audit_event
from money_console.infrastructure.models import Category as DBCategory


class CategoryRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def save(self, category: Category, *, audit_action: AuditAction | None = None) -> Category:
        db_category = self._session.get(DBCategory, category.id) if category.id else None
        now = datetime.now(UTC)

        if db_category is None:
            db_category = DBCategory(
                uuid=category.uuid,
                name=category.name,
                kakeibo_group=category.kakeibo_group.value,
                is_active=category.is_active,
                created_at=category.created_at,
                updated_at=now,
            )
            self._session.add(db_category)
            self._session.flush()
            category = Category(
                id=db_category.id,
                uuid=db_category.uuid,
                name=db_category.name,
                kakeibo_group=db_category.kakeibo_group,
                is_active=db_category.is_active,
                created_at=db_category.created_at,
                updated_at=db_category.updated_at,
            )
            record_audit_event(
                self._session,
                AuditEvent(
                    entity_type="Category",
                    entity_id=category.id,
                    entity_uuid=category.uuid,
                    action=audit_action or AuditAction.CREATE,
                    summary=(
                        f"Created category '{category.name}' "
                        f"in group {category.kakeibo_group.value}."
                    ),
                ),
            )
        else:
            db_category.name = category.name
            db_category.kakeibo_group = category.kakeibo_group.value
            db_category.is_active = category.is_active
            db_category.updated_at = now
            self._session.flush()
            object.__setattr__(category, "updated_at", now)
            record_audit_event(
                self._session,
                AuditEvent(
                    entity_type="Category",
                    entity_id=category.id,
                    entity_uuid=category.uuid,
                    action=audit_action or AuditAction.UPDATE,
                    summary=f"Updated category '{category.name}'.",
                ),
            )
        return category

    def get_by_id(self, category_id: int) -> Category | None:
        db_category = self._session.get(DBCategory, category_id)
        return self._to_domain(db_category) if db_category else None

    def get_by_name(self, name: str) -> Category | None:
        stmt = select(DBCategory).where(func.lower(DBCategory.name) == func.lower(name.strip()))
        db_category = self._session.scalar(stmt)
        return self._to_domain(db_category) if db_category else None

    def list_all(self, *, active_only: bool = False) -> Sequence[Category]:
        stmt = select(DBCategory).order_by(DBCategory.kakeibo_group, DBCategory.name)
        if active_only:
            stmt = stmt.where(DBCategory.is_active)
        db_categories = self._session.scalars(stmt).all()
        return [self._to_domain(db) for db in db_categories]

    @staticmethod
    def _to_domain(db: DBCategory) -> Category:
        return Category(
            id=db.id,
            uuid=db.uuid,
            name=db.name,
            kakeibo_group=db.kakeibo_group,
            is_active=db.is_active,
            created_at=db.created_at,
            updated_at=db.updated_at,
        )
