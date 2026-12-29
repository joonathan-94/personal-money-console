"""Compares a movement with the past, to ask before keeping what looks like a mistake."""

from __future__ import annotations

from datetime import timedelta

from money_console.application.errors import NeedsConfirmationError
from money_console.application.labels import MOVEMENT_KIND_LABELS, format_date
from money_console.application.ports import MovementFilter, UnitOfWork
from money_console.domain.doubts import (
    LEARNED_WITHIN,
    PENDING_WITHIN,
    find_pending,
    find_repeated,
    find_usual,
)
from money_console.domain.enums import MovementKind
from money_console.domain.habits import PastMovement
from money_console.domain.movement import Movement
from money_console.domain.period import business_today

COMPARED_WITHIN = timedelta(days=365)
MAX_COMPARED = 300


def ask_about(uow: UnitOfWork, movement: Movement, *, may_be_pending: bool = False) -> None:
    """Raise NeedsConfirmationError if a movement looks like a mistake.

    It is already stored, but not yet committed: the error undoes it. `may_be_pending` also
    looks for it among the dates that the recurring items still propose.
    """
    new = PastMovement(
        movement.description,
        movement.category_id,
        movement.account_id,
        movement.amount.amount,
        movement.amount.unit,
        movement.occurred_on,
    )
    questions = [
        _ask_if_repeated(uow, movement, new),
        _ask_if_unusual(uow, movement, new),
        _ask_if_pending(uow, movement, new) if may_be_pending else None,
    ]
    found = [question for question in questions if question is not None]
    if found:
        raise NeedsConfirmationError("\n".join(found))


def _ask_if_repeated(uow: UnitOfWork, movement: Movement, new: PastMovement) -> str | None:
    around = MovementFilter(
        kind=movement.kind,
        direction=movement.direction,
        start_date=new.occurred_on - LEARNED_WITHIN,
        end_date=new.occurred_on + LEARNED_WITHIN,
        min_amount=new.amount,
        max_amount=new.amount,
    )
    repeated = find_repeated(new, uow.movements.list_past(around, excluded_id=movement.id))
    if repeated is None:
        return None
    what = f"«{repeated.description}» por {repeated.money}"
    if repeated.description is None:
        what = f"un {MOVEMENT_KIND_LABELS[movement.kind].lower()} de {repeated.money}"
    account = uow.accounts.get_by_id(repeated.account_id)
    return (
        f"Ya registraste {what} el {format_date(repeated.occurred_on)} en {account.name}. ¿Es otro?"
    )


def _ask_if_unusual(uow: UnitOfWork, movement: Movement, new: PastMovement) -> str | None:
    if movement.kind is MovementKind.ADJUSTMENT:
        return None
    of_its_category = MovementFilter(
        kind=movement.kind,
        category_id=movement.category_id,
        start_date=new.occurred_on - COMPARED_WITHIN,
        end_date=new.occurred_on,
    )
    past = uow.movements.list_past(of_its_category, limit=MAX_COMPARED, excluded_id=movement.id)
    usual = find_usual(new, past)
    if usual is None:
        return None
    where = f"«{movement.description}»"
    if not usual.is_of_description:
        where = f"la categoría {uow.categories.get_by_id(movement.category_id).name}"
    verb = "recibir" if movement.kind is MovementKind.INCOME else "gastar"
    return (
        f"{new.money} es mucho más de lo habitual en {where}, donde sueles {verb} cerca de "
        f"{usual.amount}. Revisa el monto."
    )


def _ask_if_pending(uow: UnitOfWork, movement: Movement, new: PastMovement) -> str | None:
    items = [
        item
        for item in uow.recurring.list_all(active_only=True)
        if item.kind.value == movement.kind.value
    ]
    if not items:
        return None
    since = new.occurred_on - PENDING_WITHIN
    answers = uow.recurring.resolved_dates([item.id for item in items], since)
    pending = find_pending(new, items, answers, business_today())
    if pending is None:
        return None
    return (
        f"«{pending.item.name}» está pendiente en Recurrentes para el "
        f"{format_date(pending.due_on)}. Si es esto, confírmalo allí para no contarlo dos veces."
    )
