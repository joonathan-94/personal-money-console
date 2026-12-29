"""In-memory unit of work used to test use cases without a database."""

from __future__ import annotations

import json
import threading
import zlib
from collections import Counter
from collections.abc import Collection
from copy import copy
from dataclasses import replace
from decimal import Decimal

from money_console.application.errors import ImportValidationError
from money_console.application.ports import (
    ActivityRecord,
    CardMovement,
    MovementFilter,
    MovementRow,
    MovementTotal,
    PaidExpense,
    ResolvedRecord,
)
from money_console.domain.enums import MovementDirection, MovementKind
from money_console.domain.habits import PastMovement


class _FakeRepository:
    def __init__(self) -> None:
        self.rows: dict[int, object] = {}
        self.actions: list[object] = []

    def save(self, entity, *, audit_action=None):
        saved = copy(entity) if entity.id else replace(entity, id=len(self.rows) + 1)
        self.rows[saved.id] = saved
        self.actions.append(audit_action)
        return copy(saved)

    def get_by_id(self, entity_id: int):
        row = self.rows.get(entity_id)
        return copy(row) if row else None

    def get_by_name(self, name: str):
        wanted = name.strip().lower()
        return next((copy(r) for r in self.rows.values() if r.name.lower() == wanted), None)

    def list_all(self, *, active_only: bool = False):
        return [copy(r) for r in self.rows.values() if r.is_active or not active_only]


class _FakeRates(_FakeRepository):
    def get_effective_rate(self, rate_type, target_date):
        valid = [
            r
            for r in self.rows.values()
            if r.rate_type is rate_type and r.effective_date <= target_date
        ]
        return max(valid, key=lambda r: (r.effective_date, r.fetched_at, r.id), default=None)

    def list_all(self, *, rate_type=None, limit=None):
        return [r for r in self.rows.values() if rate_type in (None, r.rate_type)][:limit]

    def get_many(self, rate_ids):
        return {i: self.rows[i] for i in rate_ids}

    def get_effective_rates(self, rate_type, target_dates):
        found = {day: self.get_effective_rate(rate_type, day) for day in target_dates}
        return {day: rate for day, rate in found.items() if rate is not None}


class _FakeMovements(_FakeRepository):
    def __init__(self, categories: _FakeRepository) -> None:
        super().__init__()
        self.categories = categories
        self.tags: dict[int, frozenset[int]] = {}

    def save(self, movement, *, tag_ids=None, audit_action=None):
        saved = super().save(movement, audit_action=audit_action)
        if tag_ids is not None:
            self.tags[saved.id] = frozenset(tag_ids)
        return saved

    def add_many(self, entries, *, audit_action) -> None:
        for movement, tag_ids in entries:
            self.save(movement, tag_ids=tag_ids, audit_action=audit_action)

    def iter_rows(self, *, include_deleted: bool = False):
        return iter(
            [
                MovementRow(
                    r.id,
                    r.uuid,
                    r.account_id,
                    r.kind,
                    r.direction,
                    r.amount.amount,
                    r.amount.unit,
                    r.occurred_on,
                    r.description,
                    r.category_id,
                    r.installments,
                    r.is_deleted,
                )
                for r in sorted(self.rows.values(), key=lambda r: (r.occurred_on, r.id))
                if include_deleted or not r.is_deleted
            ]
        )

    def list_for_cards(self, since):
        return [
            CardMovement(
                r.account_id,
                r.kind,
                r.direction,
                r.amount.amount,
                r.occurred_on,
                r.description,
                r.installments,
            )
            for r in sorted(self.rows.values(), key=lambda r: (r.occurred_on, r.id))
            if not r.is_deleted
            and r.account_id in since
            and (r.installments or r.occurred_on >= since[r.account_id])
        ]

    def search(self, criteria: MovementFilter, *, limit=None, offset=0, total=None):
        rows = [
            r
            for r in self.rows.values()
            if (criteria.include_deleted or not r.is_deleted)
            and criteria.account_id in (None, r.account_id)
            and criteria.direction in (None, r.direction)
            and criteria.kind in (None, r.kind)
        ]
        return rows[offset:][:limit]

    def count(self, criteria: MovementFilter) -> int:
        return len(self.search(criteria))

    def list_past(self, criteria, *, limit=None, described=False, excluded_id=None):
        rows = [
            PastMovement(
                r.description,
                r.category_id,
                r.account_id,
                r.amount.amount,
                r.amount.unit,
                r.occurred_on,
            )
            for r in sorted(self.rows.values(), key=lambda r: (r.occurred_on, r.id), reverse=True)
            if not r.is_deleted
            and r.id != excluded_id
            and r.linked_transfer_id is None
            and r.kind is criteria.kind
            and criteria.direction in (None, r.direction)
            and criteria.category_id in (None, r.category_id)
            and (criteria.start_date or r.occurred_on) <= r.occurred_on
            and r.occurred_on <= (criteria.end_date or r.occurred_on)
            and criteria.min_amount in (None, r.amount.amount)
            and (r.description or not described)
        ]
        return rows[:limit]

    def list_by_transfer(self, transfer_id: int):
        return [
            copy(r)
            for r in self.rows.values()
            if transfer_id in (r.transfer_id, r.linked_transfer_id)
        ]

    def exists_for_account(self, account_id: int) -> bool:
        return any(r.account_id == account_id for r in self.rows.values())

    def net_totals_by_account(self) -> dict[int, Decimal]:
        totals: dict[int, Decimal] = {}
        for row in self.rows.values():
            if not row.is_deleted:
                sign = 1 if row.direction is MovementDirection.INFLOW else -1
                totals[row.account_id] = (
                    totals.get(row.account_id, Decimal(0)) + sign * row.amount.amount
                )
        return totals

    def period_totals(
        self,
        start_date,
        end_date,
        *,
        account_id=None,
        category_id=None,
        kakeibo_group=None,
        by_month=None,
    ):
        groups = {c.id: c.kakeibo_group for c in self.categories.rows.values()}
        return [
            MovementTotal(
                kind=r.kind,
                category_id=r.category_id,
                occurred_on=(
                    r.occurred_on.replace(day=1) if r.amount.unit is by_month else r.occurred_on
                ),
                amount=r.amount,
                exchange_rate_id=r.exchange_rate_id,
            )
            for r in self.rows.values()
            if (r.counts_as_real_expense or r.counts_as_real_income)
            and start_date <= r.occurred_on <= end_date
            and account_id in (None, r.account_id)
            and category_id in (None, r.category_id)
            and kakeibo_group in (None, groups.get(r.category_id))
        ]

    def tag_ids_by_movement(self, movement_ids: Collection[int] | None = None):
        if movement_ids is None:
            return dict(self.tags)
        return {i: self.tags[i] for i in movement_ids if i in self.tags}


class _FakeTransfers(_FakeRepository):
    def get_many(self, transfer_ids: Collection[int]):
        return {i: self.rows[i] for i in transfer_ids}


class _FakeBudgets(_FakeRepository):
    def delete(self, budget) -> None:
        del self.rows[budget.id]

    def list_by_period(self, period):
        return [copy(r) for r in self.rows.values() if r.period == period]


class _FakeGoals(_FakeRepository):
    def __init__(self) -> None:
        super().__init__()
        self.allocations = _FakeRepository()

    def list_all(self):
        return [copy(r) for r in self.rows.values()]

    def exists_for_account(self, account_id: int) -> bool:
        return any(r.account_id == account_id for r in self.rows.values())

    def save_allocation(self, allocation):
        return self.allocations.save(allocation)

    def get_allocation(self, allocation_id: int):
        return self.allocations.get_by_id(allocation_id)

    def list_allocations(
        self,
        goal_ids: Collection[int] | None = None,
        *,
        start_date=None,
        end_date=None,
        include_deleted: bool = False,
    ):
        return [
            copy(r)
            for r in self.allocations.rows.values()
            if (goal_ids is None or r.goal_id in goal_ids)
            and (include_deleted or not r.is_deleted)
            and (start_date is None or r.occurred_on >= start_date)
            and (end_date is None or r.occurred_on <= end_date)
        ]

    def list_allocations_by_movement(self, movement_id: int):
        return [copy(r) for r in self.allocations.rows.values() if r.movement_id == movement_id]

    def allocated_by_movement(self, movement_ids: Collection[int]) -> dict[int, Decimal]:
        totals: dict[int, Decimal] = {}
        for row in self.allocations.rows.values():
            if row.movement_id in movement_ids and not row.is_deleted:
                totals[row.movement_id] = totals.get(row.movement_id, Decimal(0)) + (
                    row.amount.amount
                )
        return totals


class _FakeReviews(_FakeRepository):
    def delete(self, review) -> None:
        del self.rows[review.id]

    def get_by_period(self, period):
        return next((copy(r) for r in self.rows.values() if r.period == period), None)

    def list_all(self):
        return sorted(map(copy, self.rows.values()), key=lambda r: r.period, reverse=True)


class _FakeRecurring(_FakeRepository):
    def __init__(self, movements: _FakeMovements, transfers: _FakeTransfers) -> None:
        super().__init__()
        self.movements, self.transfers = movements, transfers
        self.answers = _FakeRepository()

    def delete(self, item) -> None:
        del self.rows[item.id]
        for answer in [a for a in self.answers.rows.values() if a.item_id == item.id]:
            self.reopen(answer)

    def exists_for_account(self, account_id: int) -> bool:
        return any(account_id in (r.account_id, r.to_account_id) for r in self.rows.values())

    def resolve(self, resolved):
        same = (resolved.item_id, resolved.due_on)
        assert same not in {(a.item_id, a.due_on) for a in self.answers.rows.values()}
        return self.answers.save(resolved)

    def reopen(self, resolved) -> None:
        del self.answers.rows[resolved.id]

    def resolved_dates(self, item_ids: Collection[int], since):
        return {
            item_id: {
                a.due_on
                for a in self.answers.rows.values()
                if a.item_id == item_id and a.due_on >= since
            }
            for item_id in item_ids
        }

    def paid_expenses(self, start_date, end_date):
        movements = [
            (self.rows[a.item_id].name, self.movements.rows[a.movement_id])
            for a in self.answers.rows.values()
            if a.movement_id is not None
        ]
        return [
            PaidExpense(
                name=name,
                amount=m.amount,
                occurred_on=m.occurred_on,
                exchange_rate_id=m.exchange_rate_id,
            )
            for name, m in movements
            if m.kind is MovementKind.EXPENSE
            and not m.is_deleted
            and start_date <= m.occurred_on <= end_date
        ]

    def list_records(self, item_id: int):
        records = []
        for answer in self.answers.rows.values():
            movement = self.movements.rows.get(answer.movement_id)
            transfer = self.transfers.rows.get(answer.transfer_id)
            amount = movement.amount if movement else transfer.source_amount if transfer else None
            source = movement or transfer
            if answer.item_id == item_id:
                records.append(
                    ResolvedRecord(copy(answer), amount, bool(source and source.is_deleted))
                )
        return sorted(records, key=lambda r: r.resolved.due_on, reverse=True)


class _FakePlans(_FakeRepository):
    def delete(self, plan) -> None:
        del self.rows[plan.id]

    def find(self, periods):
        return {r.period: copy(r) for r in self.rows.values() if r.period in periods}

    def get_last_before(self, period):
        found = [r for r in self.rows.values() if r.period < period]
        return copy(max(found, key=lambda r: r.period, default=None))


class _FakeBackups:
    """Stands for the whole database: keeps the last tables it was given."""

    def __init__(self) -> None:
        names = ("accounts", "categories", "movements", "budgets", "savings_goals")
        added = ("kakeibo_reviews", "recurring_items", "recurring_dates", "monthly_plans")
        self.tables = {name: [] for name in (*names, *added)}
        self.on_replace = lambda: None

    def freeze(self) -> None:
        return None

    def lock(self) -> None:
        return None

    def last_change(self) -> str | None:
        rows = json.dumps(self.tables, ensure_ascii=False)
        return str(zlib.crc32(rows.encode())) if any(self.tables.values()) else None

    def export_rows(self):
        for name, rows in self.tables.items():
            yield name, (json.dumps(row, ensure_ascii=False) for row in rows)

    def parse(self, tables):
        if set(tables) != set(self.tables):
            raise ImportValidationError("Respaldo incompleto.")
        return tables

    def replace_all(self, tables) -> None:
        self.tables = tables
        self.on_replace()


class _FakeActivity:
    def __init__(self) -> None:
        self.records: list[ActivityRecord] = []

    def _find(self, criteria) -> list[ActivityRecord]:
        return [
            r
            for r in self.records
            if (not criteria.entity_types or r.entity_type in criteria.entity_types)
            and criteria.entity_id in (None, r.entity_id)
            and (criteria.since or r.occurred_at) <= r.occurred_at
            and criteria.search_text in " ".join(f"{f.before} {f.after}" for f in r.fields)
        ]

    def search(self, criteria, *, limit, offset=0):
        found = [
            r for r in self._find(criteria) if not criteria.actions or r.action in criteria.actions
        ]
        return found[offset : offset + limit]

    def count_by_action(self, criteria):
        return Counter(r.action for r in self._find(criteria))


class FakeUnitOfWork:
    def __init__(self) -> None:
        self.accounts = _FakeRepository()
        self.categories = _FakeRepository()
        self.tags = _FakeRepository()
        self.rates = _FakeRates()
        self.movements = _FakeMovements(self.categories)
        self.transfers = _FakeTransfers()
        self.budgets = _FakeBudgets()
        self.goals = _FakeGoals()
        self.reviews = _FakeReviews()
        self.recurring = _FakeRecurring(self.movements, self.transfers)
        self.plans = _FakePlans()
        self.backups = _FakeBackups()
        self.activity = _FakeActivity()
        self.commits = 0
        self._transaction = threading.local()  # The windows also read while they save.

    def __enter__(self) -> FakeUnitOfWork:
        repositories = [r for r in vars(self).values() if isinstance(r, _FakeRepository)]
        self._transaction.before = [(r, dict(r.rows)) for r in repositories]
        return self

    def __exit__(self, exc_type: type[BaseException] | None, *_: object) -> None:
        if exc_type is not None:
            for repository, rows in self._transaction.before:
                repository.rows = rows

    def commit(self) -> None:
        self.commits += 1
