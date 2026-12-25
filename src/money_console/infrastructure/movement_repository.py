from __future__ import annotations

from collections.abc import Collection, Sequence
from datetime import UTC, date, datetime
from decimal import Decimal

from sqlalchemy import Select, case, delete, func, insert, or_, select
from sqlalchemy.orm import Session

from money_console.application.ports.repositories import MovementFilter, MovementTotal
from money_console.domain.enums import MovementDirection, MovementKind
from money_console.domain.money import CurrencyUnit, Money
from money_console.domain.movement import Movement
from money_console.infrastructure.audit import (
    AuditAction,
    AuditEvent,
    record_audit_event,
)
from money_console.infrastructure.models import Category as DBCategory
from money_console.infrastructure.models import Movement as DBMovement
from money_console.infrastructure.models import MovementTag as DBMovementTag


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

    def search(
        self,
        criteria: MovementFilter,
        *,
        limit: int | None = None,
        offset: int = 0,
    ) -> Sequence[Movement]:
        stmt = (
            self._apply_filter(select(DBMovement), criteria)
            .order_by(DBMovement.occurred_on.desc(), DBMovement.id.desc())
            .limit(limit)
            .offset(offset)
        )
        return [self._to_domain(db) for db in self._session.scalars(stmt)]

    def count(self, criteria: MovementFilter) -> int:
        stmt = self._apply_filter(select(func.count(DBMovement.id)), criteria)
        return self._session.scalar(stmt) or 0

    def list_by_transfer(self, transfer_id: int) -> Sequence[Movement]:
        stmt = (
            select(DBMovement)
            .where(
                or_(
                    DBMovement.transfer_id == transfer_id,
                    DBMovement.linked_transfer_id == transfer_id,
                )
            )
            .order_by(DBMovement.id)
        )
        return [self._to_domain(db) for db in self._session.scalars(stmt)]

    def exists_for_account(self, account_id: int) -> bool:
        stmt = select(DBMovement.id).where(DBMovement.account_id == account_id).limit(1)
        return self._session.scalar(stmt) is not None

    def net_totals_by_account(self) -> dict[int, Decimal]:
        signed_amount = case(
            (DBMovement.direction == MovementDirection.INFLOW.value, DBMovement.amount),
            else_=-DBMovement.amount,
        )
        stmt = (
            select(DBMovement.account_id, func.sum(signed_amount))
            .where(DBMovement.deleted_at.is_(None))
            .group_by(DBMovement.account_id)
        )
        return {account_id: total for account_id, total in self._session.execute(stmt)}

    def period_totals(
        self, start_date: date, end_date: date, *, account_id: int | None = None
    ) -> Sequence[MovementTotal]:
        key = (
            DBMovement.kind,
            DBMovement.category_id,
            DBMovement.occurred_on,
            DBMovement.currency,
            DBMovement.exchange_rate_id,
        )
        stmt = (
            select(*key, func.sum(DBMovement.amount))
            .where(
                DBMovement.kind.in_((MovementKind.INCOME.value, MovementKind.EXPENSE.value)),
                DBMovement.deleted_at.is_(None),
                DBMovement.occurred_on.between(start_date, end_date),
            )
            .group_by(*key)
        )
        if account_id is not None:
            stmt = stmt.where(DBMovement.account_id == account_id)
        return [
            MovementTotal(
                kind=MovementKind(kind),
                category_id=category_id,
                occurred_on=occurred_on,
                amount=Money(total, CurrencyUnit(currency)),
                exchange_rate_id=rate_id,
            )
            for kind, category_id, occurred_on, currency, rate_id, total in self._session.execute(
                stmt
            )
        ]

    def set_tags(self, movement_id: int, tag_ids: Collection[int]) -> None:
        self._session.execute(delete(DBMovementTag).where(DBMovementTag.movement_id == movement_id))
        if tag_ids:
            self._session.execute(
                insert(DBMovementTag),
                [{"movement_id": movement_id, "tag_id": tag_id} for tag_id in sorted(set(tag_ids))],
            )

    def tag_ids_by_movement(self, movement_ids: Collection[int]) -> dict[int, frozenset[int]]:
        if not movement_ids:
            return {}
        stmt = select(DBMovementTag.movement_id, DBMovementTag.tag_id).where(
            DBMovementTag.movement_id.in_(movement_ids)
        )
        grouped: dict[int, set[int]] = {}
        for movement_id, tag_id in self._session.execute(stmt):
            grouped.setdefault(movement_id, set()).add(tag_id)
        return {movement_id: frozenset(tag_ids) for movement_id, tag_ids in grouped.items()}

    @staticmethod
    def _apply_filter[T: tuple](stmt: Select[T], criteria: MovementFilter) -> Select[T]:
        if criteria.kakeibo_group is not None:
            stmt = stmt.join(DBCategory, DBMovement.category_id == DBCategory.id).where(
                DBCategory.kakeibo_group == criteria.kakeibo_group.value
            )
        if not criteria.include_deleted:
            stmt = stmt.where(DBMovement.deleted_at.is_(None))
        if criteria.account_id is not None:
            stmt = stmt.where(DBMovement.account_id == criteria.account_id)
        if criteria.kind is not None:
            stmt = stmt.where(DBMovement.kind == criteria.kind.value)
        if criteria.direction is not None:
            stmt = stmt.where(DBMovement.direction == criteria.direction.value)
        if criteria.category_id is not None:
            stmt = stmt.where(DBMovement.category_id == criteria.category_id)
        if criteria.start_date is not None:
            stmt = stmt.where(DBMovement.occurred_on >= criteria.start_date)
        if criteria.end_date is not None:
            stmt = stmt.where(DBMovement.occurred_on <= criteria.end_date)
        if criteria.search_text is not None and criteria.search_text.strip():
            stmt = stmt.where(
                DBMovement.description.icontains(criteria.search_text.strip(), autoescape=True)
            )
        if criteria.min_amount is not None:
            stmt = stmt.where(DBMovement.amount >= criteria.min_amount)
        if criteria.max_amount is not None:
            stmt = stmt.where(DBMovement.amount <= criteria.max_amount)
        return stmt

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
