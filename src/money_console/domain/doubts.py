"""What may be a mistake in a movement. It may also be right, so the user always decides."""

from __future__ import annotations

from collections.abc import Collection, Iterable, Mapping, Sequence
from datetime import date, timedelta
from decimal import Decimal
from itertools import pairwise
from statistics import median
from typing import NamedTuple

from money_console.domain.habits import PastMovement
from money_console.domain.money import Money, round_to_unit
from money_console.domain.recurring import RecurringItem
from money_console.domain.text import meaning_of, words_of

# The same purchase may have been written down with another date.
REPEATED_WITHIN = timedelta(days=3)
# How far a pair of equal movements teaches that they do repeat.
LEARNED_WITHIN = timedelta(days=90)
PENDING_WITHIN = timedelta(days=7)

# With fewer movements, there is no telling what is usual.
MIN_WITH_DESCRIPTION = 5
MIN_IN_CATEGORY = 8
TIMES_THE_USUAL = 3
DEVIATIONS = 4
# Turns the median deviation into something comparable to a standard one.
_DEVIATION_SCALE = Decimal("1.4826")
_ABOVE_THE_HIGHEST = Decimal("1.25")


class Usual(NamedTuple):
    """What is normally spent on something."""

    amount: Money
    is_of_description: bool
    """Compared with the same description, or with the whole category."""


class Pending(NamedTuple):
    """A date of a recurring item that is still waiting for an answer."""

    item: RecurringItem
    due_on: date


def find_repeated(new: PastMovement, past: Iterable[PastMovement]) -> PastMovement | None:
    """Return the closest movement that may be the same one, already registered.

    `past` has the ones with the same amount within LEARNED_WITHIN. If two of them were
    already as close in time, repeating it is a habit, like two bus tickets a day.
    """

    def gap_to(movement: PastMovement) -> timedelta:
        return abs(movement.occurred_on - new.occurred_on)

    def allowed(movement: PastMovement) -> timedelta:
        # Without a description there is less to compare: only the same day is suspicious.
        return REPEATED_WITHIN if new.description and movement.description else timedelta(0)

    same = [movement for movement in past if _seem_the_same(new, movement)]
    near = [movement for movement in same if gap_to(movement) <= allowed(movement)]
    closest = min(near, key=gap_to, default=None)
    if closest is None:
        return None
    days = sorted(movement.occurred_on for movement in same)
    is_a_habit = any(later - earlier <= gap_to(closest) for earlier, later in pairwise(days))
    return None if is_a_habit else closest


def find_usual(new: PastMovement, past: Sequence[PastMovement]) -> Usual | None:
    """Return what is normally spent when the new amount is far above it, or None.

    `past` has movements of the same category. The ones with the same description are a
    better reference, once there are enough of them.
    """
    comparable = [movement for movement in past if movement.currency is new.currency]
    key = words_of(new.description or "")
    own = [m.amount for m in comparable if key and words_of(m.description or "") == key]
    is_of_description = len(own) >= MIN_WITH_DESCRIPTION
    amounts = own if is_of_description else [m.amount for m in comparable]
    if not is_of_description and (len(amounts) < MIN_IN_CATEGORY or new.category_id is None):
        return None
    # An occasional big expense drags the average, but not the median nor its deviation.
    middle = median(amounts)
    deviation = median(abs(amount - middle) for amount in amounts) * _DEVIATION_SCALE
    highest_normal = max(
        middle * TIMES_THE_USUAL,
        middle + deviation * DEVIATIONS,
        max(amounts) * _ABOVE_THE_HIGHEST,
    )
    if new.amount <= highest_normal:
        return None
    return Usual(Money(round_to_unit(middle, new.currency), new.currency), is_of_description)


def find_pending(
    new: PastMovement,
    items: Iterable[RecurringItem],
    answers: Mapping[int, Collection[date]],
    today: date,
) -> Pending | None:
    """Return the recurring item that seems to wait for this movement, or None.

    `items` are the ones of the same kind. Registering it apart would count it twice.
    """
    first, last = new.occurred_on - PENDING_WITHIN, new.occurred_on + PENDING_WITHIN
    found = [
        Pending(item, due_on)
        for item in items
        if _describe_the_same(new, item)
        for due_on in item.open_dates(today, last, answers.get(item.id, ()))
        if due_on >= first
    ]
    return min(found, key=lambda pending: abs(pending.due_on - new.occurred_on), default=None)


def _seem_the_same(new: PastMovement, other: PastMovement) -> bool:
    if (new.amount, new.currency) != (other.amount, other.currency):
        return False
    if new.description and other.description:
        return _overlap(new.description, other.description)
    return (new.category_id, new.account_id) == (other.category_id, other.account_id)


def _describe_the_same(new: PastMovement, item: RecurringItem) -> bool:
    if new.description and _overlap(new.description, item.name):
        return True
    return (new.money, new.category_id, new.account_id) == (
        item.amount,
        item.category_id,
        item.account_id,
    )


def _overlap(one: str, other: str) -> bool:
    """Tell whether two texts say the same, or one of them says a part of the other."""
    mine, theirs = meaning_of(words_of(one)), meaning_of(words_of(other))
    return bool(mine and theirs) and (mine <= theirs or theirs <= mine)
