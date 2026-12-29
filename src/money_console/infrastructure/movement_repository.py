from __future__ import annotations

from collections.abc import Collection, Iterator, Mapping, Sequence
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from operator import eq, ge, le

from sqlalchemy import (
    ColumnElement,
    Date,
    DateTime,
    Select,
    and_,
    case,
    cast,
    delete,
    func,
    insert,
    null,
    or_,
    select,
)
from sqlalchemy.orm import Session

from money_console.application.ports.repositories import (
    CardMovement,
    MovementFilter,
    MovementRow,
    MovementTotal,
)
from money_console.domain.credit_card import MAX_INSTALLMENTS
from money_console.domain.enums import KakeiboGroup, MovementDirection, MovementKind
from money_console.domain.habits import PastMovement
from money_console.domain.money import CurrencyUnit, Money
from money_console.domain.movement import Movement
from money_console.domain.text import fold
from money_console.infrastructure.audit import (
    TAGS,
    AuditAction,
    AuditEvent,
    Values,
    compare_rows,
    record_audit_event,
    record_audit_events,
)
from money_console.infrastructure.models import Category as DBCategory
from money_console.infrastructure.models import Movement as DBMovement
from money_console.infrastructure.models import MovementTag as DBMovementTag
from money_console.infrastructure.models import Tag as DBTag
from money_console.infrastructure.text_search import contains_words

ROWS_PER_READ = 2000


class MovementRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def save(
        self,
        movement: Movement,
        *,
        tag_ids: Collection[int] | None = None,
        audit_action: AuditAction | None = None,
    ) -> Movement:
        db_movement = self._session.get(DBMovement, movement.id) if movement.id else None
        now = datetime.now(UTC)

        if db_movement is None:
            db_movement = DBMovement(**self._to_values(movement, now))
            self._session.add(db_movement)
            self._session.flush()
            movement = self._to_domain(db_movement)
            action = audit_action or AuditAction.CREATE
            values = self._replace_tags(movement.id, tag_ids, is_new=True)
            record_audit_event(
                self._session, self._creation_event(movement.id, movement, action, values)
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
            db_movement.installments = movement.installments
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
                    values=self._replace_tags(movement.id, tag_ids),
                ),
            )
        return movement

    def add_many(
        self, entries: Sequence[tuple[Movement, Collection[int]]], *, audit_action: AuditAction
    ) -> None:
        if not entries:
            return
        now = datetime.now(UTC)
        # The order matters: movements of the same day are listed by id.
        # Inserting in the table and not in the entity keeps rows with empty columns together.
        table = DBMovement.__table__
        rows = [self._to_values(movement, now) for movement, _ in entries]
        ids = self._session.scalars(
            insert(table).returning(table.c.id, sort_by_parameter_order=True), rows
        ).all()
        tags = [
            {"movement_id": movement_id, "tag_id": tag_id}
            for movement_id, (_, tag_ids) in zip(ids, entries, strict=True)
            for tag_id in sorted(set(tag_ids))
        ]
        if tags:
            self._session.execute(insert(DBMovementTag), tags)
        names = self._tag_names(DBTag.id.in_({tag["tag_id"] for tag in tags})) if tags else {}
        values = compare_rows(self._session, table, [(None, row) for row in rows])
        record_audit_events(
            self._session,
            [
                self._creation_event(
                    movement_id,
                    movement,
                    audit_action,
                    fields | _tag_values({}, {tag_id: names[tag_id] for tag_id in tag_ids}),
                )
                for movement_id, (movement, tag_ids), fields in zip(
                    ids, entries, values, strict=True
                )
            ],
        )

    def get_by_id(self, movement_id: int) -> Movement | None:
        db_movement = self._session.get(DBMovement, movement_id)
        return self._to_domain(db_movement) if db_movement else None

    def search(
        self,
        criteria: MovementFilter,
        *,
        limit: int | None = None,
        offset: int = 0,
        total: int | None = None,
    ) -> Sequence[Movement]:
        order = (DBMovement.occurred_on.desc(), DBMovement.id.desc())
        # Skipping a row costs as much as reading it, so start from the closest end.
        from_the_end = limit is not None and total is not None and offset > total // 2
        if from_the_end:
            limit, offset = min(limit, total - offset), max(0, total - offset - limit)
            if limit <= 0:
                return []
            order = (DBMovement.occurred_on.asc(), DBMovement.id.asc())
        stmt = self._apply_filter(select(DBMovement), criteria)
        rows = self._session.scalars(stmt.order_by(*order).limit(limit).offset(offset)).all()
        return [self._to_domain(db) for db in (reversed(rows) if from_the_end else rows)]

    def count(self, criteria: MovementFilter) -> int:
        stmt = self._apply_filter(select(func.count(DBMovement.id)), criteria)
        return self._session.scalar(stmt) or 0

    def list_past(
        self,
        criteria: MovementFilter,
        *,
        limit: int | None = None,
        described: bool = False,
        excluded_id: int | None = None,
    ) -> list[PastMovement]:
        table = DBMovement.__table__.c
        columns = (
            table.description,
            table.category_id,
            table.account_id,
            table.amount,
            table.currency,
            table.occurred_on,
        )
        stmt = self._apply_filter(select(*columns), criteria).where(
            table.linked_transfer_id.is_(None)
        )
        if described:
            stmt = stmt.where(table.description.is_not(None))
        if excluded_id is not None:
            stmt = stmt.where(table.id != excluded_id)
        stmt = stmt.order_by(table.occurred_on.desc(), table.id.desc()).limit(limit)
        units = {unit.value: unit for unit in CurrencyUnit}
        return [
            PastMovement(description, category_id, account_id, amount, units[currency], day)
            for description, category_id, account_id, amount, currency, day in (
                self._session.execute(stmt)
            )
        ]

    def iter_rows(self, *, include_deleted: bool = False) -> Iterator[MovementRow]:
        table = DBMovement.__table__.c
        stmt = select(
            table.id,
            table.uuid,
            table.account_id,
            table.kind,
            table.direction,
            table.amount,
            table.currency,
            table.occurred_on,
            table.description,
            table.category_id,
            table.installments,
            table.deleted_at.is_not(None),
        ).order_by(table.occurred_on, table.id)
        if not include_deleted:
            stmt = stmt.where(table.deleted_at.is_(None))
        kinds = {kind.value: kind for kind in MovementKind}
        directions = {direction.value: direction for direction in MovementDirection}
        units = {unit.value: unit for unit in CurrencyUnit}
        for (
            row_id,
            uuid,
            account_id,
            kind,
            direction,
            amount,
            currency,
            occurred_on,
            description,
            category_id,
            installments,
            is_deleted,
        ) in self._session.execute(stmt.execution_options(yield_per=ROWS_PER_READ)):
            yield MovementRow(
                row_id,
                uuid,
                account_id,
                kinds[kind],
                directions[direction],
                amount,
                units[currency],
                occurred_on,
                description,
                category_id,
                installments,
                is_deleted,
            )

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
        return dict(self._session.execute(stmt).all())

    def list_for_cards(self, since: Mapping[int, date]) -> Sequence[CardMovement]:
        if not since:
            return []
        table = DBMovement.__table__.c
        # The oldest purchase that may still have an installment to come.
        longest = timedelta(days=31 * MAX_INSTALLMENTS)
        stmt = (
            select(
                table.account_id,
                table.kind,
                table.direction,
                table.amount,
                table.occurred_on,
                table.description,
                table.installments,
            )
            .where(
                table.deleted_at.is_(None),
                or_(
                    *(
                        and_(
                            table.account_id == account_id,
                            or_(
                                table.occurred_on >= day,
                                and_(
                                    table.installments.is_not(None),
                                    table.occurred_on >= day - longest,
                                ),
                            ),
                        )
                        for account_id, day in since.items()
                    )
                ),
            )
            .order_by(table.occurred_on, table.id)
        )
        return [
            CardMovement(
                account_id=account_id,
                kind=MovementKind(kind),
                direction=MovementDirection(direction),
                amount=amount,
                occurred_on=occurred_on,
                description=description,
                installments=installments,
            )
            for (
                account_id,
                kind,
                direction,
                amount,
                occurred_on,
                description,
                installments,
            ) in self._session.execute(stmt)
        ]

    def period_totals(
        self,
        start_date: date,
        end_date: date,
        *,
        account_id: int | None = None,
        category_id: int | None = None,
        kakeibo_group: KakeiboGroup | None = None,
        by_month: CurrencyUnit | None = None,
    ) -> Sequence[MovementTotal]:
        day: ColumnElement[date] = DBMovement.occurred_on
        rate_id: ColumnElement[int | None] = DBMovement.exchange_rate_id
        if by_month is not None:
            is_whole = DBMovement.currency == by_month.value
            month = func.date_trunc("month", cast(DBMovement.occurred_on, DateTime))
            day = case((is_whole, cast(month, Date)), else_=day)
            rate_id = case((is_whole, null()), else_=rate_id)
        stmt = (
            select(
                DBMovement.kind,
                DBMovement.category_id,
                day.label("total_day"),
                DBMovement.currency,
                rate_id.label("total_rate"),
                func.sum(DBMovement.amount),
            )
            .where(
                DBMovement.kind.in_((MovementKind.INCOME.value, MovementKind.EXPENSE.value)),
                DBMovement.deleted_at.is_(None),
                DBMovement.occurred_on.between(start_date, end_date),
            )
            .group_by(
                DBMovement.kind,
                DBMovement.category_id,
                "total_day",
                DBMovement.currency,
                "total_rate",
            )
        )
        if account_id is not None:
            stmt = stmt.where(DBMovement.account_id == account_id)
        if category_id is not None:
            stmt = stmt.where(DBMovement.category_id == category_id)
        if kakeibo_group is not None:
            stmt = stmt.join(DBCategory, DBMovement.category_id == DBCategory.id).where(
                DBCategory.kakeibo_group == kakeibo_group.value
            )
        return [
            MovementTotal(
                kind=MovementKind(kind),
                category_id=category_id,
                occurred_on=occurred_on,
                amount=Money(total, CurrencyUnit(currency)),
                exchange_rate_id=recorded_rate,
            )
            for (
                kind,
                category_id,
                occurred_on,
                currency,
                recorded_rate,
                total,
            ) in self._session.execute(stmt)
        ]

    def _replace_tags(
        self, movement_id: int, tag_ids: Collection[int] | None, *, is_new: bool = False
    ) -> Values:
        """Leave a movement with these tags, or with its own, and return what changed."""
        of_movement = DBMovementTag.movement_id == movement_id
        tagged = DBTag.id.in_(select(DBMovementTag.tag_id).where(of_movement))
        before = {} if is_new else self._tag_names(tagged)
        if tag_ids is None:
            return _tag_values(before, before)
        added, removed = set(tag_ids) - before.keys(), before.keys() - set(tag_ids)
        if removed:
            gone = DBMovementTag.tag_id.in_(removed)
            self._session.execute(delete(DBMovementTag).where(of_movement, gone))
        names = {}
        if added:
            self._session.execute(
                insert(DBMovementTag),
                [{"movement_id": movement_id, "tag_id": tag_id} for tag_id in sorted(added)],
            )
            names = self._tag_names(DBTag.id.in_(added))
        kept = {tag_id: name for tag_id, name in before.items() if tag_id not in removed}
        return _tag_values(before, kept | names)

    def _tag_names(self, condition: ColumnElement[bool]) -> dict[int, str]:
        return dict(self._session.execute(select(DBTag.id, DBTag.name).where(condition)).all())

    def tag_ids_by_movement(
        self, movement_ids: Collection[int] | None = None
    ) -> dict[int, frozenset[int]]:
        stmt = select(DBMovementTag.movement_id, DBMovementTag.tag_id)
        if movement_ids is not None:
            if not movement_ids:
                return {}
            stmt = stmt.where(DBMovementTag.movement_id.in_(movement_ids))
        grouped: dict[int, set[int]] = {}
        for movement_id, tag_id in self._session.execute(stmt):
            grouped.setdefault(movement_id, set()).add(tag_id)
        return {movement_id: frozenset(tag_ids) for movement_id, tag_ids in grouped.items()}

    @staticmethod
    def _apply_filter[T: tuple](stmt: Select[T], criteria: MovementFilter) -> Select[T]:
        """Add only the conditions in use, so PostgreSQL can choose an index for them."""
        kind, direction, group = criteria.kind, criteria.direction, criteria.kakeibo_group
        comparisons = (
            (DBMovement.account_id, eq, criteria.account_id),
            (DBMovement.kind, eq, kind and kind.value),
            (DBMovement.direction, eq, direction and direction.value),
            (DBMovement.category_id, eq, criteria.category_id),
            (DBMovement.occurred_on, ge, criteria.start_date),
            (DBMovement.occurred_on, le, criteria.end_date),
            (DBMovement.amount, ge, criteria.min_amount),
            (DBMovement.amount, le, criteria.max_amount),
        )
        stmt = stmt.where(
            *(compare(column, value) for column, compare, value in comparisons if value is not None)
        )
        if criteria.search_text and criteria.search_text.strip():
            stmt = stmt.where(contains_words(DBMovement.description, criteria.search_text))
        if group is not None:
            stmt = stmt.join(DBCategory, DBMovement.category_id == DBCategory.id).where(
                DBCategory.kakeibo_group == group.value
            )
        if not criteria.include_deleted:
            stmt = stmt.where(DBMovement.deleted_at.is_(None))
        return stmt

    @staticmethod
    def _to_values(movement: Movement, now: datetime) -> dict[str, object]:
        return {
            "uuid": movement.uuid,
            "account_id": movement.account_id,
            "kind": movement.kind.value,
            "direction": movement.direction.value,
            "amount": movement.amount.amount,
            "currency": movement.amount.unit.value,
            "occurred_on": movement.occurred_on,
            "description": movement.description,
            "category_id": movement.category_id,
            "transfer_id": movement.transfer_id,
            "linked_transfer_id": movement.linked_transfer_id,
            "exchange_rate_id": movement.exchange_rate_id,
            "installments": movement.installments,
            "created_at": movement.created_at,
            "updated_at": now,
            "deleted_at": movement.deleted_at,
        }

    @staticmethod
    def _creation_event(
        movement_id: int, movement: Movement, action: AuditAction, values: Values
    ) -> AuditEvent:
        return AuditEvent(
            entity_type="Movement",
            entity_id=movement_id,
            entity_uuid=movement.uuid,
            action=action,
            summary=(
                f"Created {movement.kind.value} movement of "
                f"{movement.amount} on account {movement.account_id}."
            ),
            values=values,
        )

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
            installments=db.installments,
            created_at=db.created_at,
            updated_at=db.updated_at,
            deleted_at=db.deleted_at,
        )


def _tag_values(before: Mapping[int, str], after: Mapping[int, str]) -> Values:
    """Return the names of the tags that a movement had and has, for its history."""
    pair = [", ".join(sorted(names.values(), key=fold)) or None for names in (before, after)]
    return {TAGS: pair} if pair != [None, None] else {}
