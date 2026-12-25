from __future__ import annotations

from collections.abc import Sequence
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from money_console.domain.budget import Budget
from money_console.domain.enums import AuditAction, BudgetStatus, CurrencyUnit, KakeiboGroup
from money_console.domain.money import Money
from money_console.domain.period import Period
from money_console.infrastructure.audit import AuditEvent, record_audit_event
from money_console.infrastructure.models import Budget as DBBudget


class BudgetRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def save(self, budget: Budget, *, audit_action: AuditAction | None = None) -> Budget:
        db_budget = self._session.get(DBBudget, budget.id) if budget.id else None
        action = audit_action or AuditAction.UPDATE
        if db_budget is None:
            db_budget = DBBudget(uuid=budget.uuid, created_at=budget.created_at)
            self._session.add(db_budget)
            action = audit_action or AuditAction.CREATE

        closed_actual = budget.closed_actual_amount
        db_budget.period = str(budget.period)
        db_budget.scope_type = budget.scope.value
        db_budget.kakeibo_group = budget.kakeibo_group.value if budget.kakeibo_group else None
        db_budget.category_id = budget.category_id
        db_budget.planned_amount = budget.planned_amount.amount
        db_budget.currency = budget.planned_amount.unit.value
        db_budget.status = budget.status.value
        db_budget.closed_actual_amount = closed_actual.amount if closed_actual else None
        db_budget.updated_at = datetime.now(UTC)
        self._session.flush()

        saved = self._to_domain(db_budget)
        self._record(saved, action)
        return saved

    def delete(self, budget: Budget) -> None:
        self._session.delete(self._session.get_one(DBBudget, budget.id))
        self._session.flush()
        self._record(budget, AuditAction.DELETE)

    def get_by_id(self, budget_id: int) -> Budget | None:
        db_budget = self._session.get(DBBudget, budget_id)
        return self._to_domain(db_budget) if db_budget else None

    def list_by_period(self, period: Period) -> Sequence[Budget]:
        stmt = select(DBBudget).where(DBBudget.period == str(period)).order_by(DBBudget.id)
        return [self._to_domain(db) for db in self._session.scalars(stmt)]

    def _record(self, budget: Budget, action: AuditAction) -> None:
        scope = budget.kakeibo_group or f"category {budget.category_id}"
        record_audit_event(
            self._session,
            AuditEvent(
                entity_type="Budget",
                entity_id=budget.id,
                entity_uuid=budget.uuid,
                action=action,
                summary=(
                    f"{action.value} {budget.status.value} budget of {budget.planned_amount} "
                    f"for {scope} in {budget.period}."
                ),
            ),
        )

    @staticmethod
    def _to_domain(db: DBBudget) -> Budget:
        currency = CurrencyUnit(db.currency)
        return Budget(
            id=db.id,
            uuid=db.uuid,
            period=Period.parse(db.period),
            planned_amount=Money(db.planned_amount, currency),
            kakeibo_group=KakeiboGroup(db.kakeibo_group) if db.kakeibo_group else None,
            category_id=db.category_id,
            status=BudgetStatus(db.status),
            closed_actual_amount=(
                Money(db.closed_actual_amount, currency)
                if db.closed_actual_amount is not None
                else None
            ),
            created_at=db.created_at,
            updated_at=db.updated_at,
        )
