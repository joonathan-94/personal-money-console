"""Keeps savings goals consistent with the movements that back their allocations."""

from __future__ import annotations

from collections.abc import Collection, Iterable
from decimal import Decimal

from money_console.application.errors import ConflictError
from money_console.application.ports import UnitOfWork
from money_console.domain.money import Money
from money_console.domain.movement import Movement
from money_console.domain.savings_goal import GoalProgressCalculator


def save_movement(
    uow: UnitOfWork, movement: Movement, tag_ids: Collection[int] | None = None
) -> Movement:
    """Store a movement and update the goal allocations linked to it.

    Deleting or restoring the movement does the same with its allocations. Other changes
    are rejected when the movement can no longer back what was allocated.
    """
    before = uow.movements.get_by_id(movement.id) if movement.id is not None else None
    saved = uow.movements.save(movement, tag_ids=tag_ids)
    if before is not None:
        _sync_allocations(uow, before, saved)
    return saved


def refresh_achievement(uow: UnitOfWork, goal_ids: Iterable[int]) -> None:
    """Switch open goals between active and achieved according to what is saved."""
    for goal_id in goal_ids:
        goal = uow.goals.get_by_id(goal_id)
        progress = GoalProgressCalculator.calculate(
            goal.target_amount, uow.goals.list_allocations([goal_id])
        )
        if goal.update_achievement(progress.saved):
            uow.goals.save(goal)


def _sync_allocations(uow: UnitOfWork, before: Movement, saved: Movement) -> None:
    # Allocations removed earlier have another deletion time and must stay removed.
    linked = [
        allocation
        for allocation in uow.goals.list_allocations_by_movement(saved.id)
        if allocation.deleted_at == before.deleted_at
    ]
    if not linked:
        return
    if not saved.is_deleted:
        allocated = Money(sum((a.amount.amount for a in linked), Decimal(0)), before.amount.unit)
        if (
            saved.account_id != before.account_id
            or not all(allocation.matches(saved) for allocation in linked)
            or allocated.amount > saved.amount.amount
        ):
            raise ConflictError(
                f"Este movimiento respalda {allocated} en metas de ahorro. "
                "Quita esa asignación en la sección Metas antes de cambiarlo así."
            )
    changed = [
        allocation
        for allocation in linked
        if (allocation.occurred_on, allocation.deleted_at) != (saved.occurred_on, saved.deleted_at)
    ]
    for allocation in changed:
        allocation.occurred_on = saved.occurred_on
        allocation.deleted_at = saved.deleted_at
        uow.goals.save_allocation(allocation)
    refresh_achievement(uow, {allocation.goal_id for allocation in changed})
