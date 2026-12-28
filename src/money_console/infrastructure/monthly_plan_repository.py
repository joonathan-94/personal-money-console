from __future__ import annotations

from collections.abc import Collection
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from money_console.domain.enums import AuditAction, CurrencyUnit
from money_console.domain.money import Money
from money_console.domain.monthly_plan import MonthlyPlan
from money_console.domain.period import Period
from money_console.infrastructure.audit import AuditEvent, record_audit_event
from money_console.infrastructure.models import MonthlyPlan as DBPlan


class MonthlyPlanRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def save(self, plan: MonthlyPlan) -> MonthlyPlan:
        db_plan = self._session.get(DBPlan, plan.id) if plan.id else None
        action = AuditAction.UPDATE
        if db_plan is None:
            db_plan = DBPlan(uuid=plan.uuid, period=str(plan.period), created_at=plan.created_at)
            self._session.add(db_plan)
            action = AuditAction.CREATE

        db_plan.expected_income = plan.expected_income.amount
        db_plan.savings_target = plan.savings_target.amount
        db_plan.currency = plan.expected_income.unit.value
        db_plan.updated_at = datetime.now(UTC)
        self._session.flush()

        saved = self._to_domain(db_plan)
        self._record(saved, action)
        return saved

    def delete(self, plan: MonthlyPlan) -> None:
        self._session.delete(self._session.get_one(DBPlan, plan.id))
        self._session.flush()
        self._record(plan, AuditAction.DELETE)

    def find(self, periods: Collection[Period]) -> dict[Period, MonthlyPlan]:
        stmt = select(DBPlan).where(DBPlan.period.in_([str(period) for period in periods]))
        plans = map(self._to_domain, self._session.scalars(stmt))
        return {plan.period: plan for plan in plans}

    def get_last_before(self, period: Period) -> MonthlyPlan | None:
        stmt = (
            select(DBPlan)
            .where(DBPlan.period < str(period))
            .order_by(DBPlan.period.desc())
            .limit(1)
        )
        db_plan = self._session.scalar(stmt)
        return self._to_domain(db_plan) if db_plan else None

    def _record(self, plan: MonthlyPlan, action: AuditAction) -> None:
        record_audit_event(
            self._session,
            AuditEvent(
                entity_type="MonthlyPlan",
                entity_id=plan.id,
                entity_uuid=plan.uuid,
                action=action,
                summary=(
                    f"{action.value} plan of {plan.period}: income {plan.expected_income}, "
                    f"savings {plan.savings_target}."
                ),
            ),
        )

    @staticmethod
    def _to_domain(db: DBPlan) -> MonthlyPlan:
        currency = CurrencyUnit(db.currency)
        return MonthlyPlan(
            id=db.id,
            uuid=db.uuid,
            period=Period.parse(db.period),
            expected_income=Money(db.expected_income, currency),
            savings_target=Money(db.savings_target, currency),
            created_at=db.created_at,
            updated_at=db.updated_at,
        )
