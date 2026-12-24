from __future__ import annotations

from collections.abc import Sequence
from datetime import UTC, date, datetime
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from money_console.domain.enums import KakeiboGroup, MovementKind
from money_console.domain.money import CurrencyUnit, Money
from money_console.domain.movement import Movement
from money_console.infrastructure.audit import (
    AuditAction,
    AuditEvent,
    record_audit_event,
)
from money_console.infrastructure.models import Category as DBCategory
from money_console.infrastructure.models import Movement as DBMovement


class MovementRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def save(
        self,
        movement: Movement,
        *,
        audit_action: AuditAction | None = None,
    ) -> Movement:
        db_movement = self._session.get(DBMovement, movement.id) if movement.id else None
        now = datetime.now(UTC)

        if db_movement is None:
            db_movement = DBMovement(
                uuid=movement.uuid,
                account_id=movement.account_id,
                kind=movement.kind.value,
                direction=movement.direction.value,
                amount=movement.amount.amount,
                currency=movement.amount.unit.value,
                occurred_on=movement.occurred_on,
                description=movement.description,
                category_id=movement.category_id,
                transfer_id=movement.transfer_id,
                linked_transfer_id=movement.linked_transfer_id,
                exchange_rate_id=movement.exchange_rate_id,
                created_at=movement.created_at,
                updated_at=now,
                deleted_at=movement.deleted_at,
            )
            self._session.add(db_movement)
            self._session.flush()
            movement = self._to_domain(db_movement)
            record_audit_event(
                self._session,
                AuditEvent(
                    entity_type="Movement",
                    entity_id=movement.id,
                    entity_uuid=movement.uuid,
                    action=audit_action or AuditAction.CREATE,
                    summary=(
                        f"Created {movement.kind.value} movement of "
                        f"{movement.amount} on account {movement.account_id}."
                    ),
                ),
            )
        else:
            default_action = self._infer_update_action(db_movement, movement)
            db_movement.account_id = movement.account_id
            db_movement.kind = movement.kind.value
            db_movement.direction = movement.direction.value
            db_movement.amount = movement.amount.amount
            db_movement.currency = movement.amount.unit.value
            db_movement.occurred_on = movement.occurred_on
            db_movement.description = movement.description
            db_movement.category_id = movement.category_id
            db_movement.transfer_id = movement.transfer_id
            db_movement.linked_transfer_id = movement.linked_transfer_id
            db_movement.exchange_rate_id = movement.exchange_rate_id
            db_movement.updated_at = now
            db_movement.deleted_at = movement.deleted_at
            self._session.flush()
            verb = {
                AuditAction.SOFT_DELETE: "Deleted",
                AuditAction.RESTORE: "Restored",
            }.get(audit_action or default_action, "Updated")
            object.__setattr__(movement, "updated_at", now)
            record_audit_event(
                self._session,
                AuditEvent(
                    entity_type="Movement",
                    entity_id=movement.id,
                    entity_uuid=movement.uuid,
                    action=audit_action or default_action,
                    summary=f"{verb} {movement.kind.value} movement {movement.id}.",
                ),
            )
        return movement

    def get_by_id(self, movement_id: int) -> Movement | None:
        db_movement = self._session.get(DBMovement, movement_id)
        return self._to_domain(db_movement) if db_movement else None

    def list_by_account(
        self,
        account_id: int,
        *,
        include_deleted: bool = False,
        start_date: date | None = None,
        end_date: date | None = None,
    ) -> Sequence[Movement]:
        return self.search(
            account_id=account_id,
            include_deleted=include_deleted,
            start_date=start_date,
            end_date=end_date,
        )

    def search(
        self,
        *,
        account_id: int | None = None,
        kind: MovementKind | None = None,
        category_id: int | None = None,
        kakeibo_group: KakeiboGroup | None = None,
        start_date: date | None = None,
        end_date: date | None = None,
        search_text: str | None = None,
        min_amount: Decimal | None = None,
        max_amount: Decimal | None = None,
        include_deleted: bool = False,
    ) -> Sequence[Movement]:
        stmt = select(DBMovement)
        if kakeibo_group is not None:
            stmt = stmt.join(DBCategory, DBMovement.category_id == DBCategory.id).where(
                DBCategory.kakeibo_group == kakeibo_group.value
            )
        if not include_deleted:
            stmt = stmt.where(DBMovement.deleted_at.is_(None))
        if account_id is not None:
            stmt = stmt.where(DBMovement.account_id == account_id)
        if kind is not None:
            stmt = stmt.where(DBMovement.kind == kind.value)
        if category_id is not None:
            stmt = stmt.where(DBMovement.category_id == category_id)
        if start_date is not None:
            stmt = stmt.where(DBMovement.occurred_on >= start_date)
        if end_date is not None:
            stmt = stmt.where(DBMovement.occurred_on <= end_date)
        if search_text is not None and search_text.strip():
            stmt = stmt.where(
                DBMovement.description.icontains(search_text.strip(), autoescape=True)
            )
        if min_amount is not None:
            stmt = stmt.where(DBMovement.amount >= min_amount)
        if max_amount is not None:
            stmt = stmt.where(DBMovement.amount <= max_amount)

        stmt = stmt.order_by(DBMovement.occurred_on.desc(), DBMovement.id.desc())
        db_movements = self._session.scalars(stmt).all()
        return [self._to_domain(db) for db in db_movements]

    @staticmethod
    def _infer_update_action(stored: DBMovement, movement: Movement) -> AuditAction:
        if stored.deleted_at is None and movement.deleted_at is not None:
            return AuditAction.SOFT_DELETE
        if stored.deleted_at is not None and movement.deleted_at is None:
            return AuditAction.RESTORE
        return AuditAction.UPDATE

    @staticmethod
    def _to_domain(db: DBMovement) -> Movement:
        currency = CurrencyUnit(db.currency)
        return Movement(
            id=db.id,
            uuid=db.uuid,
            account_id=db.account_id,
            kind=db.kind,
            direction=db.direction,
            amount=Money(db.amount, currency),
            occurred_on=db.occurred_on,
            description=db.description,
            category_id=db.category_id,
            transfer_id=db.transfer_id,
            linked_transfer_id=db.linked_transfer_id,
            exchange_rate_id=db.exchange_rate_id,
            created_at=db.created_at,
            updated_at=db.updated_at,
            deleted_at=db.deleted_at,
        )
