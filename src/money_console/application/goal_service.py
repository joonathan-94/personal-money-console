from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime
from decimal import Decimal

from money_console.application.checks import check_date, check_text, require_account
from money_console.application.dto import AllocationDTO, GoalDTO, LinkableMovementDTO
from money_console.application.errors import ConflictError, NotFoundError, ValidationError
from money_console.application.goal_allocations import refresh_achievement
from money_console.application.ports import MovementFilter, UnitOfWork, UnitOfWorkFactory
from money_console.domain.account import Account
from money_console.domain.enums import (
    AccountNature,
    AllocationDirection,
    AuditAction,
    CurrencyUnit,
)
from money_console.domain.money import Money
from money_console.domain.movement import Movement
from money_console.domain.savings_goal import (
    GoalAllocation,
    GoalProgressCalculator,
    SavingsGoal,
)

LINKABLE_LIMIT = 200


@dataclass(frozen=True, slots=True)
class GoalInput:
    """Editable goal data. Without `account_id` the goal is virtual."""

    name: str
    target_amount: Decimal
    currency: CurrencyUnit
    target_date: date | None = None
    account_id: int | None = None


@dataclass(frozen=True, slots=True)
class AllocationInput:
    """A contribution or withdrawal in the goal currency.

    Goals with an account need `movement_id` and take its date; virtual goals need
    `occurred_on` instead.
    """

    direction: AllocationDirection
    amount: Decimal
    occurred_on: date | None = None
    movement_id: int | None = None
    note: str | None = None


class GoalService:
    def __init__(self, uow_factory: UnitOfWorkFactory) -> None:
        self._uow_factory = uow_factory

    def create(self, data: GoalInput) -> GoalDTO:
        goal = SavingsGoal(
            name=data.name,
            target_amount=Money(data.target_amount, data.currency),
            target_date=data.target_date,
            account_id=data.account_id,
        )
        with self._uow_factory() as uow:
            self._check_account(uow, data)
            return self._commit(uow, uow.goals.save(goal))

    def update(self, goal_id: int, data: GoalInput) -> GoalDTO:
        with self._uow_factory() as uow:
            current = self._get(uow, goal_id)
            if not current.is_open:
                raise ConflictError("Reabre la meta antes de editarla.")
            self._check_account(uow, data, current)
            updated = replace(
                current,
                name=data.name,
                target_amount=Money(data.target_amount, data.currency),
                target_date=data.target_date,
                account_id=data.account_id,
            )
            changes_meaning = (updated.account_id, updated.target_amount.unit) != (
                current.account_id,
                current.target_amount.unit,
            )
            if changes_meaning and uow.goals.list_allocations([goal_id], include_deleted=True):
                raise ConflictError(
                    "No se puede cambiar la cuenta ni la moneda de una meta con aportes. "
                    "Crea una meta nueva si lo necesitas."
                )
            uow.goals.save(updated)
            refresh_achievement(uow, [goal_id])
            return self._commit(uow, self._get(uow, goal_id))

    def close(self, goal_id: int) -> GoalDTO:
        """Finish a goal: it keeps its history and accepts no more allocations."""
        with self._uow_factory() as uow:
            goal = self._get(uow, goal_id)
            goal.close()
            return self._commit(uow, uow.goals.save(goal))

    def archive(self, goal_id: int) -> GoalDTO:
        with self._uow_factory() as uow:
            goal = self._get(uow, goal_id)
            goal.archive()
            return self._commit(uow, uow.goals.save(goal, audit_action=AuditAction.ARCHIVE))

    def reopen(self, goal_id: int) -> GoalDTO:
        with self._uow_factory() as uow:
            goal = self._get(uow, goal_id)
            if goal.is_open:
                raise ConflictError("La meta ya está abierta.")
            progress = GoalProgressCalculator.calculate(
                goal.target_amount, uow.goals.list_allocations([goal_id])
            )
            goal.reopen(progress.saved)
            return self._commit(uow, uow.goals.save(goal, audit_action=AuditAction.RESTORE))

    def list_all(self, *, include_finished: bool = False) -> tuple[GoalDTO, ...]:
        with self._uow_factory() as uow:
            result = self._build(uow)
        return tuple(dto for dto in result if dto.is_open or include_finished)

    def allocate(self, goal_id: int, data: AllocationInput) -> GoalDTO:
        with self._uow_factory() as uow:
            goal = self._get(uow, goal_id)
            movement = None
            if data.movement_id is not None:
                movement = uow.movements.get_by_id(data.movement_id)
                if movement is None:
                    raise NotFoundError(f"El movimiento {data.movement_id} no existe.")
            occurred_on = movement.occurred_on if movement else data.occurred_on
            if occurred_on is None:
                raise ValidationError("Indica la fecha del aporte o retiro.")
            check_date(occurred_on)
            check_text(data.note)
            allocation = GoalAllocation(
                goal_id=goal_id,
                direction=data.direction,
                amount=Money(data.amount, goal.target_amount.unit),
                occurred_on=occurred_on,
                movement_id=data.movement_id,
                note=data.note,
            )
            goal.check_allocation(allocation, movement)
            if movement is not None:
                available = self._available(uow, movement)
                if allocation.amount.amount > available.amount:
                    raise ValidationError(
                        f"Ese movimiento solo tiene {available} sin asignar a metas."
                    )
            uow.goals.save_allocation(allocation)
            self._require_not_negative(uow, goal, "No puedes retirar más de lo ahorrado.")
            refresh_achievement(uow, [goal_id])
            return self._commit(uow, self._get(uow, goal_id))

    def remove_allocation(self, allocation_id: int) -> GoalDTO:
        """Undo a contribution or withdrawal; the linked movement does not change."""
        with self._uow_factory() as uow:
            allocation = uow.goals.get_allocation(allocation_id)
            if allocation is None or allocation.is_deleted:
                raise NotFoundError("El aporte o retiro ya no existe.")
            goal = self._get(uow, allocation.goal_id)
            if not goal.is_open:
                raise ConflictError("Reabre la meta antes de cambiar sus aportes.")
            allocation.deleted_at = datetime.now(UTC)
            uow.goals.save_allocation(allocation)
            self._require_not_negative(
                uow, goal, "Quita antes los retiros: superarían lo que queda ahorrado."
            )
            refresh_achievement(uow, [goal.id])
            return self._commit(uow, self._get(uow, goal.id))

    def list_linkable_movements(
        self, goal_id: int, direction: AllocationDirection
    ) -> tuple[LinkableMovementDTO, ...]:
        """Return the latest movements of the goal account with money left to allocate."""
        with self._uow_factory() as uow:
            goal = self._get(uow, goal_id)
            if goal.is_virtual:
                return ()
            movements = uow.movements.search(
                MovementFilter(account_id=goal.account_id, direction=direction.movement_direction),
                limit=LINKABLE_LIMIT,
            )
            allocated = uow.goals.allocated_by_movement([movement.id for movement in movements])
        result = []
        for movement in movements:
            left = movement.amount.amount - allocated.get(movement.id, Decimal(0))
            if left > 0:
                result.append(
                    LinkableMovementDTO(
                        id=movement.id,
                        kind=movement.kind,
                        occurred_on=movement.occurred_on,
                        description=movement.description,
                        amount=movement.amount,
                        available=Money(left, movement.amount.unit),
                    )
                )
        return tuple(result)

    @staticmethod
    def _available(uow: UnitOfWork, movement: Movement) -> Money:
        allocated = uow.goals.allocated_by_movement([movement.id]).get(movement.id, Decimal(0))
        return movement.amount - Money(allocated, movement.amount.unit)

    @staticmethod
    def _require_not_negative(uow: UnitOfWork, goal: SavingsGoal, message: str) -> None:
        progress = GoalProgressCalculator.calculate(
            goal.target_amount, uow.goals.list_allocations([goal.id])
        )
        if progress.saved.is_negative:
            raise ValidationError(message)

    @staticmethod
    def _check_account(
        uow: UnitOfWork, data: GoalInput, current: SavingsGoal | None = None
    ) -> None:
        if data.account_id is None:
            return
        account = require_account(
            uow, data.account_id, current_id=current.account_id if current else None
        )
        if account.nature is not AccountNature.ASSET:
            raise ValidationError(
                "Una meta de ahorro necesita una cuenta con dinero tuyo, no una deuda."
            )
        if account.currency is not data.currency:
            raise ValidationError(
                f"La meta debe estar en {account.currency.value}, la moneda de su cuenta."
            )

    def _commit(self, uow: UnitOfWork, goal: SavingsGoal) -> GoalDTO:
        result = next(dto for dto in self._build(uow) if dto.id == goal.id)
        uow.commit()
        return result

    @staticmethod
    def _get(uow: UnitOfWork, goal_id: int) -> SavingsGoal:
        goal = uow.goals.get_by_id(goal_id)
        if goal is None:
            raise NotFoundError(f"La meta {goal_id} no existe.")
        return goal

    @staticmethod
    def _build(uow: UnitOfWork) -> list[GoalDTO]:
        return build_goals(uow, uow.accounts.list_all(), uow.movements.net_totals_by_account())


def build_goals(
    uow: UnitOfWork, accounts: Iterable[Account], net_totals: Mapping[int, Decimal]
) -> list[GoalDTO]:
    """Build every goal at once: those sharing an account must fit in its balance."""
    goals = uow.goals.list_all()
    allocations: defaultdict[int, list[GoalAllocation]] = defaultdict(list)
    for allocation in uow.goals.list_allocations():
        allocations[allocation.goal_id].append(allocation)
    progress = {
        goal.id: GoalProgressCalculator.calculate(goal.target_amount, allocations[goal.id])
        for goal in goals
    }
    accounts_by_id = {account.id: account for account in accounts}
    reserved: defaultdict[int, Decimal] = defaultdict(Decimal)
    for goal in goals:
        if goal.is_open and goal.account_id is not None:
            reserved[goal.account_id] += progress[goal.id].saved.amount

    def lacks_funds(goal: SavingsGoal) -> bool:
        if not goal.is_open or goal.account_id is None:
            return False
        balance = accounts_by_id[goal.account_id].initial_balance.amount
        balance += net_totals.get(goal.account_id, Decimal(0))
        return reserved[goal.account_id] > max(balance, Decimal(0))

    return [
        GoalDTO(
            id=goal.id,
            name=goal.name,
            target=goal.target_amount,
            target_date=goal.target_date,
            account_id=goal.account_id,
            account_name=accounts_by_id[goal.account_id].name if goal.account_id else None,
            status=goal.status,
            is_open=goal.is_open,
            saved=progress[goal.id].saved,
            remaining=progress[goal.id].remaining,
            percent=progress[goal.id].percent,
            allocations=tuple(AllocationDTO.from_entity(a) for a in allocations[goal.id]),
            lacks_funds=lacks_funds(goal),
        )
        for goal in goals
    ]
