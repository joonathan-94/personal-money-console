"""Reads the history that `audit` writes, with the name each record has now."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Collection, Sequence

from sqlalchemy import Select, Text, cast, exists, func, literal, null, select, union_all
from sqlalchemy.orm import Session, aliased

from money_console.application.ports import (
    ActivityFilter,
    ActivityRecord,
    ActivitySubject,
    FieldChange,
)
from money_console.domain.enums import AuditAction, CurrencyUnit
from money_console.domain.money import Money
from money_console.infrastructure.models import (
    Account,
    AuditEvent,
    Budget,
    Category,
    ExchangeRate,
    GoalAllocation,
    KakeiboReview,
    MonthlyPlan,
    Movement,
    RecurringDate,
    RecurringItem,
    SavingsGoal,
    Tag,
    Transfer,
)


class ActivityRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def search(
        self, criteria: ActivityFilter, *, limit: int, offset: int = 0
    ) -> Sequence[ActivityRecord]:
        """Return the newest events first."""
        stmt = select(AuditEvent)
        if criteria.entity_types:
            stmt = stmt.where(AuditEvent.entity_type.in_(criteria.entity_types))
        if criteria.actions:
            stmt = stmt.where(AuditEvent.action.in_([action.value for action in criteria.actions]))
        if criteria.entity_id is not None:
            stmt = stmt.where(AuditEvent.entity_id == criteria.entity_id)
        # A transfer has an event of its own, so those of its two movements would repeat it.
        part_of_transfer = exists().where(
            AuditEvent.entity_type == "Movement",
            Movement.id == AuditEvent.entity_id,
            Movement.transfer_id.is_not(None),
        )
        stmt = (
            stmt.where(~part_of_transfer)
            .order_by(AuditEvent.occurred_at.desc(), AuditEvent.id.desc())
            .limit(limit)
            .offset(offset)
        )
        events = self._session.scalars(stmt).all()
        ids: dict[str, set[int]] = defaultdict(set)
        for event in events:
            if event.entity_id is not None:
                ids[event.entity_type].add(event.entity_id)
        subjects = self._subjects(ids)
        return [
            ActivityRecord(
                id=event.id,
                occurred_at=event.occurred_at,
                entity_type=event.entity_type,
                action=AuditAction(event.action),
                subject=subjects.get((event.entity_type, event.entity_id)),
                changes=tuple(
                    FieldChange(field, *(values or (None, None)), is_private=values is None)
                    for field, values in (event.changes or {}).items()
                ),
            )
            for event in events
        ]

    def _subjects(self, ids: dict[str, set[int]]) -> dict[tuple[str, int | None], ActivitySubject]:
        queries = [
            _SUBJECTS[entity_type](wanted)
            for entity_type, wanted in ids.items()
            if entity_type in _SUBJECTS
        ]
        if not queries:
            return {}
        return {
            (entity_type, entity_id): ActivitySubject(
                name=name,
                kind=kind,
                amount=None if amount is None else Money(amount, CurrencyUnit(unit)),
                day=day,
            )
            for entity_type, entity_id, name, kind, amount, unit, day in self._session.execute(
                union_all(*queries)
            )
        }


def _subject(
    entity_type: str,
    entity: type,
    ids: Collection[int],
    *,
    name: object = None,
    kind: object = None,
    amount: object = None,
    unit: object = None,
    day: object = None,
) -> Select:
    """Select the same columns for any kind of record, so all of them fit in one query."""

    def as_text(value: object) -> object:
        return cast(null() if value is None else value, Text)

    return select(
        literal(entity_type),
        entity.id,
        as_text(name),
        as_text(kind),
        cast(null(), Movement.amount.type) if amount is None else amount,
        as_text(unit),
        as_text(day),
    ).where(entity.id.in_(ids))


def _movements(ids: Collection[int]) -> Select:
    name = func.coalesce(func.nullif(Movement.description, ""), Category.name)
    return _subject(
        "Movement",
        Movement,
        ids,
        name=name,
        kind=Movement.kind,
        amount=Movement.amount,
        unit=Movement.currency,
        day=Movement.occurred_on,
    ).outerjoin(Category, Category.id == Movement.category_id)


def _transfers(ids: Collection[int]) -> Select:
    origin, destination = aliased(Account), aliased(Account)
    return (
        _subject(
            "Transfer",
            Transfer,
            ids,
            name=origin.name + " → " + destination.name,
            amount=Transfer.source_amount,
            unit=Transfer.source_currency,
            day=Transfer.occurred_on,
        )
        .join(origin, origin.id == Transfer.from_account_id)
        .join(destination, destination.id == Transfer.to_account_id)
    )


def _budgets(ids: Collection[int]) -> Select:
    return _subject(
        "Budget",
        Budget,
        ids,
        name=Category.name,
        kind=Budget.kakeibo_group,
        amount=Budget.planned_amount,
        unit=Budget.currency,
        day=Budget.period,
    ).outerjoin(Category, Category.id == Budget.category_id)


def _allocations(ids: Collection[int]) -> Select:
    return _subject(
        "GoalAllocation",
        GoalAllocation,
        ids,
        name=SavingsGoal.name,
        kind=GoalAllocation.direction,
        amount=GoalAllocation.amount,
        unit=SavingsGoal.currency,
        day=GoalAllocation.occurred_on,
    ).join(SavingsGoal, SavingsGoal.id == GoalAllocation.goal_id)


def _dates(ids: Collection[int]) -> Select:
    return _subject(
        "RecurringDate",
        RecurringDate,
        ids,
        name=RecurringItem.name,
        kind=RecurringDate.status,
        day=RecurringDate.due_on,
    ).join(RecurringItem, RecurringItem.id == RecurringDate.item_id)


_SUBJECTS = {
    "Movement": _movements,
    "Transfer": _transfers,
    "Budget": _budgets,
    "GoalAllocation": _allocations,
    "RecurringDate": _dates,
    "Account": lambda ids: _subject("Account", Account, ids, name=Account.name),
    "Category": lambda ids: _subject("Category", Category, ids, name=Category.name),
    "Tag": lambda ids: _subject("Tag", Tag, ids, name=Tag.name),
    "ExchangeRate": lambda ids: _subject(
        "ExchangeRate",
        ExchangeRate,
        ids,
        name=ExchangeRate.rate_type,
        kind=ExchangeRate.value_clp,  # Not an amount: it has more decimals than a peso.
        day=ExchangeRate.effective_date,
    ),
    "SavingsGoal": lambda ids: _subject(
        "SavingsGoal",
        SavingsGoal,
        ids,
        name=SavingsGoal.name,
        amount=SavingsGoal.target_amount,
        unit=SavingsGoal.currency,
    ),
    "RecurringItem": lambda ids: _subject(
        "RecurringItem",
        RecurringItem,
        ids,
        name=RecurringItem.name,
        kind=RecurringItem.kind,
        amount=RecurringItem.amount,
        unit=RecurringItem.currency,
    ),
    "KakeiboReview": lambda ids: _subject(
        "KakeiboReview", KakeiboReview, ids, day=KakeiboReview.period
    ),
    "MonthlyPlan": lambda ids: _subject(
        "MonthlyPlan",
        MonthlyPlan,
        ids,
        amount=MonthlyPlan.expected_income,
        unit=MonthlyPlan.currency,
        day=MonthlyPlan.period,
    ),
}
