"""What the user usually registers, to propose the rest of a movement from its description."""

from __future__ import annotations

from bisect import bisect_left
from collections import defaultdict
from collections.abc import Collection, Iterable, Mapping
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from functools import partial
from heapq import nlargest
from itertools import islice, pairwise
from typing import NamedTuple

from money_console.domain.enums import CurrencyUnit
from money_console.domain.money import Money
from money_console.domain.text import meaning_of, words_of

# What happened three months ago counts half as much as what happened today.
HALF_LIFE_DAYS = 90
CLEAR_SHARE = 0.6
# Another description is weaker evidence, so it has to agree more.
CLEAR_SHARE_OF_SIMILAR = 0.75
MIN_LIKENESS = 0.5
PRICES_KEPT = 10
MAX_COMPLETIONS = 6
_AFTER_ANY_WORD = "\U0010ffff"

type Votes[T] = defaultdict[T, float]
_no_votes = partial(defaultdict, float)


class PastMovement(NamedTuple):
    """What matters of a stored movement to compare the next one with it."""

    description: str | None
    category_id: int | None
    account_id: int
    amount: Decimal
    currency: CurrencyUnit
    occurred_on: date

    @property
    def money(self) -> Money:
        return Money(self.amount, self.currency)


@dataclass(frozen=True, slots=True)
class Completion:
    """A description that was used before."""

    description: str
    category_id: int | None


@dataclass(frozen=True, slots=True)
class Proposal:
    """What the past says about a description. What is not clear stays empty."""

    category_id: int | None = None
    account_id: int | None = None
    amount: Money | None = None
    """Only for what usually costs the same."""
    last: PastMovement | None = None
    """The latest one with that description, if there was any."""


@dataclass(slots=True)
class _Habit:
    """Everything registered with the same description."""

    words: tuple[str, ...]
    last: PastMovement
    weight: float = 0.0
    spellings: Votes[str] = field(default_factory=_no_votes)
    categories: Votes[int] = field(default_factory=_no_votes)
    accounts: Votes[int] = field(default_factory=_no_votes)
    prices: list[Decimal] = field(default_factory=list)
    """The latest ones first, all in the currency of the last movement."""

    def usual_price(self) -> Money | None:
        """Return the last price if it changes only from time to time."""
        if len(self.prices) < 2:
            return None
        kept = sum(newer == older for newer, older in pairwise(self.prices))
        if 2 * kept < len(self.prices) - 1:
            return None
        return self.last.money


class Habits:
    """The descriptions of the past and what goes with each one.

    Every word leads to the descriptions that have it. The words are sorted, so the ones that
    start like what is being typed are together and a binary search finds them.
    """

    def __init__(
        self,
        past: Iterable[PastMovement] = (),
        today: date = date.max,
        *,
        accounts: Collection[int] = (),
        categories: Collection[int] = (),
    ) -> None:
        """Read the movements, the latest first.

        `accounts` and `categories` are the ones that can still be chosen: what was
        registered with others does not stop the new ones from being proposed.
        """
        self._habits: dict[tuple[str, ...], _Habit] = {}
        known: dict[str, tuple[str, ...]] = {}
        for movement in past:
            description = movement.description or ""
            words = known.get(description)
            if words is None:
                words = known[description] = words_of(description)
            if not words:
                continue
            habit = self._habits.get(words)
            if habit is None:
                habit = self._habits[words] = _Habit(words, movement)
            age = max((today - movement.occurred_on).days, 0)
            weight = 0.5 ** (age / HALF_LIFE_DAYS)
            habit.weight += weight
            habit.spellings[description] += weight
            if movement.category_id in categories:
                habit.categories[movement.category_id] += weight
            if movement.account_id in accounts:
                habit.accounts[movement.account_id] += weight
            if movement.currency is habit.last.currency and len(habit.prices) < PRICES_KEPT:
                habit.prices.append(movement.amount)

        self._with_word: defaultdict[str, set[tuple[str, ...]]] = defaultdict(set)
        for words in self._habits:
            for word in words:
                self._with_word[word].add(words)
        self._vocabulary = sorted(self._with_word)

    @property
    def is_empty(self) -> bool:
        return not self._habits

    def complete(self, typed: str, limit: int = MAX_COMPLETIONS) -> list[Completion]:
        """Return the descriptions with words that start like the typed ones, in any order.

        The ones that begin like the text go first and, among them, the most usual.
        Without a text, they are the most usual of all.
        """
        typed_words = words_of(typed)
        found: Collection[tuple[str, ...]] = self._habits
        if typed_words:
            found = set.intersection(*(self._starting_with(word) for word in typed_words))
        start = " ".join(typed_words)

        def rank(habit: _Habit) -> tuple[bool, float]:
            return " ".join(habit.words).startswith(start), habit.weight

        # In the order of the habits, so between equals the latest one goes first.
        matches = (habit for words, habit in self._habits.items() if words in found)
        return [
            Completion(_favorite(habit.spellings), _favorite(habit.categories))
            for habit in nlargest(limit, matches, key=rank)
        ]

    def recall(self, description: str) -> Proposal:
        """Return what usually goes with a description.

        For one that was never used, only the category, if similar ones agree on it.
        """
        words = words_of(description)
        habit = self._habits.get(words)
        if habit is not None:
            return Proposal(
                category_id=_clear_favorite(habit.categories, CLEAR_SHARE),
                account_id=_clear_favorite(habit.accounts, CLEAR_SHARE),
                amount=habit.usual_price(),
                last=habit.last,
            )
        return Proposal(category_id=self._category_of_similar(_topic_of(words)))

    def _starting_with(self, prefix: str) -> set[tuple[str, ...]]:
        first = bisect_left(self._vocabulary, prefix)
        last = bisect_left(self._vocabulary, prefix + _AFTER_ANY_WORD, first)
        return set().union(*(self._with_word[w] for w in islice(self._vocabulary, first, last)))

    def _category_of_similar(self, topic: frozenset[str]) -> int | None:
        votes: Votes[int] = _no_votes()
        for words in set().union(*(self._with_word.get(word, ()) for word in topic)):
            likeness = _likeness(topic, _topic_of(words))
            if likeness >= MIN_LIKENESS:
                for category_id, weight in self._habits[words].categories.items():
                    votes[category_id] += weight * likeness
        return _clear_favorite(votes, CLEAR_SHARE_OF_SIMILAR)


def _topic_of(words: Iterable[str]) -> frozenset[str]:
    """Leave out the numbers too: sharing a year does not mean being about the same."""
    return frozenset(word for word in meaning_of(words) if not word.isdecimal())


def _likeness(one: frozenset[str], other: frozenset[str]) -> float:
    """Return how much of the shortest text is also in the other one."""
    return len(one & other) / max(min(len(one), len(other)), 1)


def _favorite[T](votes: Mapping[T, float]) -> T | None:
    return max(votes, key=votes.__getitem__, default=None)


def _clear_favorite[T](votes: Mapping[T, float], share: float) -> T | None:
    """Return what has at least that share of the votes."""
    favorite = _favorite(votes)
    if favorite is None or votes[favorite] < share * sum(votes.values()):
        return None
    return favorite
