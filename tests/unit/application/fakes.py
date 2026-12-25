"""In-memory unit of work used to test use cases without a database."""

from __future__ import annotations

from collections.abc import Collection
from copy import copy
from dataclasses import replace
from decimal import Decimal

from money_console.application.errors import ImportValidationError
from money_console.application.ports import MovementFilter, MovementTotal
from money_console.domain.enums import MovementDirection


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

    def list_all(self, *, rate_type=None):
        return [r for r in self.rows.values() if rate_type in (None, r.rate_type)]


class _FakeMovements(_FakeRepository):
    def __init__(self) -> None:
        super().__init__()
        self.tags: dict[int, frozenset[int]] = {}

    def search(self, criteria: MovementFilter, *, limit: int | None = None, offset: int = 0):
        rows = [
            r
            for r in self.rows.values()
            if (criteria.include_deleted or not r.is_deleted)
            and criteria.account_id in (None, r.account_id)
            and criteria.direction in (None, r.direction)
        ]
        return rows[offset:][:limit]

    def count(self, criteria: MovementFilter) -> int:
        return len(self.search(criteria))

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

    def period_totals(self, start_date, end_date, *, account_id=None):
        return [
            MovementTotal(
                kind=r.kind,
                category_id=r.category_id,
                occurred_on=r.occurred_on,
                amount=r.amount,
                exchange_rate_id=r.exchange_rate_id,
            )
            for r in self.rows.values()
            if (r.counts_as_real_expense or r.counts_as_real_income)
            and start_date <= r.occurred_on <= end_date
            and account_id in (None, r.account_id)
        ]

    def set_tags(self, movement_id: int, tag_ids: Collection[int]) -> None:
        self.tags[movement_id] = frozenset(tag_ids)

    def tag_ids_by_movement(self, movement_ids: Collection[int]) -> dict[int, frozenset[int]]:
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

    def list_allocations(self, goal_ids: Collection[int], *, include_deleted: bool = False):
        return [
            copy(r)
            for r in self.allocations.rows.values()
            if r.goal_id in goal_ids and (include_deleted or not r.is_deleted)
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


class _FakeBackups:
    """Stands for the whole database: keeps the last tables it was given."""

    def __init__(self) -> None:
        names = ("accounts", "categories", "movements", "budgets", "savings_goals")
        self.tables = {name: [] for name in (*names, "kakeibo_reviews")}
        self.on_replace = lambda: None

    def dump(self):
        return self.tables

    def validate(self, tables) -> None:
        if set(tables) != set(self.tables):
            raise ImportValidationError("Respaldo incompleto.")

    def lock(self, *, exclusive: bool) -> None:
        return None

    def replace_all(self, tables) -> None:
        self.tables = tables
        self.on_replace()


class FakeUnitOfWork:
    def __init__(self) -> None:
        self.accounts = _FakeRepository()
        self.categories = _FakeRepository()
        self.tags = _FakeRepository()
        self.rates = _FakeRates()
        self.movements = _FakeMovements()
        self.transfers = _FakeTransfers()
        self.budgets = _FakeBudgets()
        self.goals = _FakeGoals()
        self.reviews = _FakeReviews()
        self.backups = _FakeBackups()
        self.commits = 0

    def __enter__(self) -> FakeUnitOfWork:
        return self

    def __exit__(self, *_: object) -> None:
        return None

    def commit(self) -> None:
        self.commits += 1
