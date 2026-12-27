from __future__ import annotations

from collections.abc import Collection, Sequence
from datetime import UTC, date, datetime
from decimal import Decimal

from sqlalchemy import Select, func, select
from sqlalchemy.orm import Session

from money_console.domain.enums import (
    AllocationDirection,
    AuditAction,
    CurrencyUnit,
    GoalStatus,
)
from money_console.domain.money import Money
from money_console.domain.savings_goal import GoalAllocation, SavingsGoal
from money_console.infrastructure.audit import AuditEvent, record_audit_event
from money_console.infrastructure.models import GoalAllocation as DBAllocation
from money_console.infrastructure.models import SavingsGoal as DBGoal


class SavingsGoalRepository:
    """Stores the goal aggregate. Allocations take their currency from the goal."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def save(self, goal: SavingsGoal, *, audit_action: AuditAction | None = None) -> SavingsGoal:
        db_goal = self._session.get(DBGoal, goal.id) if goal.id else None
        action = audit_action or AuditAction.UPDATE
        if db_goal is None:
            db_goal = DBGoal(uuid=goal.uuid, created_at=goal.created_at)
            self._session.add(db_goal)
            action = audit_action or AuditAction.CREATE

        db_goal.name = goal.name
        db_goal.target_amount = goal.target_amount.amount
        db_goal.currency = goal.target_amount.unit.value
        db_goal.target_date = goal.target_date
        db_goal.account_id = goal.account_id
        db_goal.status = goal.status.value
        db_goal.updated_at = datetime.now(UTC)
        self._session.flush()

        saved = self._to_domain(db_goal)
        record_audit_event(
            self._session,
            AuditEvent(
                entity_type="SavingsGoal",
                entity_id=saved.id,
                entity_uuid=saved.uuid,
                action=action,
                summary=(
                    f"{action.value} {saved.status.value} goal '{saved.name}' "
                    f"of {saved.target_amount}."
                ),
            ),
        )
        return saved

    def get_by_id(self, goal_id: int) -> SavingsGoal | None:
        db_goal = self._session.get(DBGoal, goal_id)
        return self._to_domain(db_goal) if db_goal else None

    def list_all(self) -> Sequence[SavingsGoal]:
        stmt = select(DBGoal).order_by(func.lower(DBGoal.name), DBGoal.id)
        return [self._to_domain(db) for db in self._session.scalars(stmt)]

    def exists_for_account(self, account_id: int) -> bool:
        stmt = select(DBGoal.id).where(DBGoal.account_id == account_id).limit(1)
        return self._session.scalar(stmt) is not None

    def save_allocation(self, allocation: GoalAllocation) -> GoalAllocation:
        db_allocation = self._session.get(DBAllocation, allocation.id) if allocation.id else None
        if db_allocation is None:
            db_allocation = DBAllocation(uuid=allocation.uuid, created_at=allocation.created_at)
            self._session.add(db_allocation)
            action = AuditAction.CREATE
        elif db_allocation.deleted_at is None and allocation.deleted_at is not None:
            action = AuditAction.SOFT_DELETE
        elif db_allocation.deleted_at is not None and allocation.deleted_at is None:
            action = AuditAction.RESTORE
        else:
            action = AuditAction.UPDATE

        db_allocation.goal_id = allocation.goal_id
        db_allocation.movement_id = allocation.movement_id
        db_allocation.direction = allocation.direction.value
        db_allocation.amount = allocation.amount.amount
        db_allocation.occurred_on = allocation.occurred_on
        db_allocation.note = allocation.note
        db_allocation.deleted_at = allocation.deleted_at
        self._session.flush()

        saved = self._allocation_to_domain(db_allocation, allocation.amount.unit)
        record_audit_event(
            self._session,
            AuditEvent(
                entity_type="GoalAllocation",
                entity_id=saved.id,
                entity_uuid=saved.uuid,
                action=action,
                summary=(
                    f"{action.value} {saved.direction.value} of {saved.amount} "
                    f"on goal {saved.goal_id}."
                ),
            ),
        )
        return saved

    def get_allocation(self, allocation_id: int) -> GoalAllocation | None:
        stmt = self._select_allocations().where(DBAllocation.id == allocation_id)
        return next(iter(self._load_allocations(stmt)), None)

    def list_allocations(
        self,
        goal_ids: Collection[int] | None = None,
        *,
        start_date: date | None = None,
        end_date: date | None = None,
        include_deleted: bool = False,
    ) -> Sequence[GoalAllocation]:
        stmt = self._select_allocations()
        if not include_deleted:
            stmt = stmt.where(DBAllocation.deleted_at.is_(None))
        if goal_ids is not None:
            if not goal_ids:
                return []
            stmt = stmt.where(DBAllocation.goal_id.in_(goal_ids))
        if start_date is not None:
            stmt = stmt.where(DBAllocation.occurred_on >= start_date)
        if end_date is not None:
            stmt = stmt.where(DBAllocation.occurred_on <= end_date)
        return self._load_allocations(
            stmt.order_by(DBAllocation.occurred_on.desc(), DBAllocation.id.desc())
        )

    def list_allocations_by_movement(self, movement_id: int) -> Sequence[GoalAllocation]:
        return self._load_allocations(
            self._select_allocations()
            .where(DBAllocation.movement_id == movement_id)
            .order_by(DBAllocation.id)
        )

    def allocated_by_movement(self, movement_ids: Collection[int]) -> dict[int, Decimal]:
        if not movement_ids:
            return {}
        stmt = (
            select(DBAllocation.movement_id, func.sum(DBAllocation.amount))
            .where(DBAllocation.movement_id.in_(movement_ids), DBAllocation.deleted_at.is_(None))
            .group_by(DBAllocation.movement_id)
        )
        return {movement_id: total for movement_id, total in self._session.execute(stmt)}

    @staticmethod
    def _select_allocations() -> Select[tuple[DBAllocation, str]]:
        return select(DBAllocation, DBGoal.currency).join(DBGoal, DBAllocation.goal_id == DBGoal.id)

    def _load_allocations(self, stmt: Select[tuple[DBAllocation, str]]) -> list[GoalAllocation]:
        return [
            self._allocation_to_domain(db, CurrencyUnit(currency))
            for db, currency in self._session.execute(stmt)
        ]

    @staticmethod
    def _allocation_to_domain(db: DBAllocation, currency: CurrencyUnit) -> GoalAllocation:
        return GoalAllocation(
            id=db.id,
            uuid=db.uuid,
            goal_id=db.goal_id,
            movement_id=db.movement_id,
            direction=AllocationDirection(db.direction),
            amount=Money(db.amount, currency),
            occurred_on=db.occurred_on,
            note=db.note,
            created_at=db.created_at,
            deleted_at=db.deleted_at,
        )

    @staticmethod
    def _to_domain(db: DBGoal) -> SavingsGoal:
        return SavingsGoal(
            id=db.id,
            uuid=db.uuid,
            name=db.name,
            target_amount=Money(db.target_amount, CurrencyUnit(db.currency)),
            target_date=db.target_date,
            account_id=db.account_id,
            status=GoalStatus(db.status),
            created_at=db.created_at,
            updated_at=db.updated_at,
        )
