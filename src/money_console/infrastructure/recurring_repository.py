from __future__ import annotations

from collections import defaultdict
from collections.abc import Collection, Sequence
from datetime import UTC, date, datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from money_console.application.ports import PaidExpense, ResolvedRecord
from money_console.domain.enums import (
    AuditAction,
    CurrencyUnit,
    Frequency,
    MovementKind,
    RecurringKind,
    ResolutionStatus,
)
from money_console.domain.money import Money
from money_console.domain.recurring import RecurringItem, ResolvedDate
from money_console.infrastructure.audit import AuditEvent, record_audit_event
from money_console.infrastructure.models import Movement as DBMovement
from money_console.infrastructure.models import RecurringDate as DBDate
from money_console.infrastructure.models import RecurringItem as DBItem
from money_console.infrastructure.models import Transfer as DBTransfer


class RecurringRepository:
    """Stores what repeats and what was decided about each of its dates."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def save(
        self, item: RecurringItem, *, audit_action: AuditAction | None = None
    ) -> RecurringItem:
        db_item = self._session.get(DBItem, item.id) if item.id else None
        action = audit_action or AuditAction.UPDATE
        if db_item is None:
            db_item = DBItem(uuid=item.uuid, created_at=item.created_at)
            self._session.add(db_item)
            action = audit_action or AuditAction.CREATE

        db_item.name = item.name
        db_item.kind = item.kind.value
        db_item.account_id = item.account_id
        db_item.to_account_id = item.to_account_id
        db_item.category_id = item.category_id
        db_item.amount = item.amount.amount
        db_item.currency = item.amount.unit.value
        db_item.frequency = item.frequency.value
        db_item.starts_on = item.starts_on
        db_item.ends_on = item.ends_on
        db_item.resumed_on = item.resumed_on
        db_item.is_active = item.is_active
        db_item.updated_at = datetime.now(UTC)
        self._session.flush()

        saved = self._to_domain(db_item)
        self._record(saved, action)
        return saved

    def delete(self, item: RecurringItem) -> None:
        self._session.delete(self._session.get_one(DBItem, item.id))
        self._session.flush()
        self._record(item, AuditAction.DELETE)

    def get_by_id(self, item_id: int) -> RecurringItem | None:
        db_item = self._session.get(DBItem, item_id)
        return self._to_domain(db_item) if db_item else None

    def list_all(self, *, active_only: bool = False) -> Sequence[RecurringItem]:
        stmt = select(DBItem).order_by(func.lower(DBItem.name), DBItem.id)
        if active_only:
            stmt = stmt.where(DBItem.is_active)
        return [self._to_domain(db) for db in self._session.scalars(stmt)]

    def exists_for_account(self, account_id: int) -> bool:
        stmt = select(DBItem.id).where(
            (DBItem.account_id == account_id) | (DBItem.to_account_id == account_id)
        )
        return self._session.scalar(stmt.limit(1)) is not None

    def resolve(self, resolved: ResolvedDate) -> ResolvedDate:
        db_date = DBDate(
            uuid=resolved.uuid,
            item_id=resolved.item_id,
            due_on=resolved.due_on,
            status=resolved.status.value,
            movement_id=resolved.movement_id,
            transfer_id=resolved.transfer_id,
            created_at=resolved.created_at,
        )
        self._session.add(db_date)
        self._session.flush()
        saved = self._date_to_domain(db_date)
        self._record_date(saved, AuditAction.CREATE)
        return saved

    def reopen(self, resolved: ResolvedDate) -> None:
        self._session.delete(self._session.get_one(DBDate, resolved.id))
        self._session.flush()
        self._record_date(resolved, AuditAction.DELETE)

    def resolved_dates(self, item_ids: Collection[int], since: date) -> dict[int, set[date]]:
        if not item_ids:
            return {}
        stmt = select(DBDate.item_id, DBDate.due_on).where(
            DBDate.item_id.in_(item_ids), DBDate.due_on >= since
        )
        found: defaultdict[int, set[date]] = defaultdict(set)
        for item_id, due_on in self._session.execute(stmt):
            found[item_id].add(due_on)
        return found

    def paid_expenses(self, start_date: date, end_date: date) -> Sequence[PaidExpense]:
        stmt = (
            select(
                DBItem.name,
                DBMovement.amount,
                DBMovement.currency,
                DBMovement.occurred_on,
                DBMovement.exchange_rate_id,
            )
            .join(DBDate, DBDate.movement_id == DBMovement.id)
            .join(DBItem, DBDate.item_id == DBItem.id)
            .where(
                DBMovement.kind == MovementKind.EXPENSE.value,
                DBMovement.deleted_at.is_(None),
                DBMovement.occurred_on.between(start_date, end_date),
            )
            .order_by(DBMovement.occurred_on, DBMovement.id)
        )
        return [
            PaidExpense(
                name=name,
                amount=Money(amount, CurrencyUnit(currency)),
                occurred_on=occurred_on,
                exchange_rate_id=rate_id,
            )
            for name, amount, currency, occurred_on, rate_id in self._session.execute(stmt)
        ]

    def list_records(self, item_id: int) -> Sequence[ResolvedRecord]:
        stmt = (
            select(
                DBDate,
                func.coalesce(DBMovement.amount, DBTransfer.source_amount),
                func.coalesce(DBMovement.currency, DBTransfer.source_currency),
                func.coalesce(DBMovement.deleted_at, DBTransfer.deleted_at),
            )
            .outerjoin(DBMovement, DBDate.movement_id == DBMovement.id)
            .outerjoin(DBTransfer, DBDate.transfer_id == DBTransfer.id)
            .where(DBDate.item_id == item_id)
            .order_by(DBDate.due_on.desc())
        )
        return [
            ResolvedRecord(
                resolved=self._date_to_domain(db_date),
                amount=None if amount is None else Money(amount, CurrencyUnit(currency)),
                is_deleted=deleted_at is not None,
            )
            for db_date, amount, currency, deleted_at in self._session.execute(stmt)
        ]

    def _record(self, item: RecurringItem, action: AuditAction) -> None:
        record_audit_event(
            self._session,
            AuditEvent(
                entity_type="RecurringItem",
                entity_id=item.id,
                entity_uuid=item.uuid,
                action=action,
                summary=(
                    f"{action.value} {item.frequency.value} {item.kind.value} '{item.name}' "
                    f"of {item.amount}."
                ),
            ),
        )

    def _record_date(self, resolved: ResolvedDate, action: AuditAction) -> None:
        record_audit_event(
            self._session,
            AuditEvent(
                entity_type="RecurringDate",
                entity_id=resolved.id,
                entity_uuid=resolved.uuid,
                action=action,
                summary=(
                    f"{action.value} {resolved.status.value} date {resolved.due_on} "
                    f"of recurring item {resolved.item_id}."
                ),
            ),
        )

    @staticmethod
    def _date_to_domain(db: DBDate) -> ResolvedDate:
        return ResolvedDate(
            id=db.id,
            uuid=db.uuid,
            item_id=db.item_id,
            due_on=db.due_on,
            status=ResolutionStatus(db.status),
            movement_id=db.movement_id,
            transfer_id=db.transfer_id,
            created_at=db.created_at,
        )

    @staticmethod
    def _to_domain(db: DBItem) -> RecurringItem:
        return RecurringItem(
            id=db.id,
            uuid=db.uuid,
            name=db.name,
            kind=RecurringKind(db.kind),
            amount=Money(db.amount, CurrencyUnit(db.currency)),
            account_id=db.account_id,
            to_account_id=db.to_account_id,
            category_id=db.category_id,
            frequency=Frequency(db.frequency),
            starts_on=db.starts_on,
            ends_on=db.ends_on,
            resumed_on=db.resumed_on,
            is_active=db.is_active,
            created_at=db.created_at,
            updated_at=db.updated_at,
        )
