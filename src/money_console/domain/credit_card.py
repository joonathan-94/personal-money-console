"""Billing cycle of a credit card: what each statement asks for and until when."""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import ROUND_FLOOR, Decimal

from money_console.domain.enums import DomainError
from money_console.domain.money import Money, round_to_unit
from money_console.domain.period import Period

MIN_INSTALLMENTS, MAX_INSTALLMENTS = 2, 48


class CardValidationError(DomainError):
    """Raised when a rule of a credit card fails."""


@dataclass(frozen=True, order=True, slots=True)
class Statement:
    """Purchases from `start` to `closing`, both included, to be paid by `due`."""

    start: date
    closing: date
    due: date


@dataclass(frozen=True, slots=True)
class CardTerms:
    """What the bank agreed for a card. A month without one of the days uses its last one."""

    closing_day: int
    due_day: int
    credit_limit: Money | None = None
    minimum_percent: Decimal | None = None

    def __post_init__(self) -> None:
        if not all(1 <= day <= 31 for day in (self.closing_day, self.due_day)):
            raise CardValidationError("El día de corte y el de pago van del 1 al 31.")
        if self.credit_limit is not None and not self.credit_limit.is_positive:
            raise CardValidationError("El cupo debe ser mayor que cero.")
        percent = self.minimum_percent
        if percent is not None and not (0 < percent <= 100 and percent == round(percent, 2)):
            raise CardValidationError(
                "El pago mínimo es un porcentaje de hasta 100, con dos decimales como máximo."
            )

    def statement_of(self, day: date) -> Statement:
        """Return the statement that includes what is bought on a day."""
        month = Period(day.year, day.month)
        return self._closing_in(
            month if day <= _day_in(month, self.closing_day) else month.shift(1)
        )

    def shift(self, statement: Statement, months: int) -> Statement:
        closing = statement.closing
        return self._closing_in(Period(closing.year, closing.month).shift(months))

    def _closing_in(self, month: Period) -> Statement:
        return Statement(
            start=_day_in(month.shift(-1), self.closing_day) + timedelta(days=1),
            closing=_day_in(month, self.closing_day),
            due=_day_in(month if self.due_day > self.closing_day else month.shift(1), self.due_day),
        )


def _day_in(month: Period, day: int) -> date:
    return month.start.replace(day=min(day, month.end.day))


@dataclass(frozen=True, slots=True)
class CardEntry:
    """Something that changes the debt: a purchase adds to it and a payment is negative."""

    occurred_on: date
    amount: Money
    installments: int = 1

    def left_after(self, terms: CardTerms, statement: Statement) -> Money:
        """Return the part that the statements after this one will ask for."""
        asked = self._asked_until(terms, statement)
        if asked == 0:
            return self.amount
        if asked == self.installments:
            return self.amount - self.amount
        share = installment_of(self.amount, self.installments)
        return Money(share.amount * (self.installments - asked), share.unit)

    def asked_in(self, terms: CardTerms, statement: Statement) -> tuple[int, Money] | None:
        """Return the number and the amount of its installment in a statement, if any."""
        number, before = self._asked_until(terms, statement), terms.shift(statement, -1)
        if number == self._asked_until(terms, before):
            return None
        return number, self.left_after(terms, before) - self.left_after(terms, statement)

    def _asked_until(self, terms: CardTerms, statement: Statement) -> int:
        if self.installments == 1:  # Almost all of them: there is nothing to count.
            return int(self.occurred_on <= statement.closing)
        first, last = terms.statement_of(self.occurred_on).closing, statement.closing
        months = (last.year - first.year) * 12 + last.month - first.month + 1
        return min(max(months, 0), self.installments)


def installment_of(amount: Money, count: int) -> Money:
    """Return each installment but the first one, which also takes what does not divide."""
    step = round_to_unit(Decimal(0), amount.unit)
    return Money((amount.amount / count).quantize(step, rounding=ROUND_FLOOR), amount.unit)


@dataclass(frozen=True, slots=True)
class CardStatus:
    """Where a card stands. `to_pay`, `next_amount` and `later` add up to the debt."""

    last: Statement
    """The latest statement that has closed."""
    open: Statement
    billed: Money
    """What the latest statement asked for."""
    to_pay: Money
    """What is still missing of that amount."""
    pay_by: date
    """Before today when a payment is late."""
    minimum: Money | None
    """An estimate of what is missing of the minimum payment."""
    next_amount: Money
    """What the open statement would ask for if it closed today."""
    later: Money
    """Installments that will come in later statements."""
    debt: Money
    """Negative when more was paid than what was owed."""
    available: Money | None


def review_card(
    terms: CardTerms, debt: Money, recent: Iterable[CardEntry], today: date
) -> CardStatus:
    """Split the debt of a card between its statements.

    `recent` needs what happened since `first_day_needed` and the purchases whose
    installments go on: everything older is already inside the debt. A payment always goes
    to what is owed for longer.
    """
    current = terms.statement_of(today)
    last, previous = terms.shift(current, -1), terms.shift(current, -2)
    entries = list(recent)

    def left_after(statement: Statement) -> Money:
        return _add((e.left_after(terms, statement) for e in _charges(entries)), debt)

    nothing = debt - debt
    left = left_after(last)
    pending = debt - left
    paid_since = -_add((e.amount for e in _credits(entries, last)), debt)
    billed = _at_least(pending + paid_since, nothing)
    to_pay = _at_least(pending, nothing)
    is_late = (debt - left_after(previous)).is_positive
    # Paying in advance leaves less for the next statement.
    in_favor = to_pay - pending
    next_amount = _at_least(left - left_after(current) - in_favor, nothing)
    return CardStatus(
        last=last,
        open=current,
        billed=billed,
        to_pay=to_pay,
        pay_by=previous.due if is_late else last.due,
        minimum=_minimum_left(terms, billed, to_pay, paid_since),
        next_amount=next_amount,
        later=_at_least(debt - to_pay - next_amount, nothing),
        debt=debt,
        available=None if terms.credit_limit is None else terms.credit_limit - debt,
    )


def first_day_needed(terms: CardTerms, today: date) -> date:
    """Return since when review_card() needs every movement of the card."""
    return terms.shift(terms.statement_of(today), -1).start


def balance_before(
    terms: CardTerms, debt: Money, entries: Sequence[CardEntry], statement: Statement
) -> Money:
    """Return what was owed of the previous statements when one began.

    `entries` needs everything since then and the purchases whose installments go on.
    """
    before = terms.shift(statement, -1)
    left = _add((e.left_after(terms, before) for e in _charges(entries)), debt)
    return debt - left - _add((e.amount for e in _credits(entries, before)), debt)


def _charges(entries: Iterable[CardEntry]) -> Iterable[CardEntry]:
    return (entry for entry in entries if entry.amount.is_positive)


def _credits(entries: Iterable[CardEntry], since: Statement) -> Iterable[CardEntry]:
    """Return what was paid after a statement closed."""
    return (e for e in entries if e.amount.is_negative and e.occurred_on > since.closing)


def _add(amounts: Iterable[Money], like: Money) -> Money:
    return sum(amounts, start=like - like)


def _at_least(amount: Money, floor: Money) -> Money:
    return amount if amount.amount > floor.amount else floor


def _minimum_left(
    terms: CardTerms, billed: Money, to_pay: Money, paid_since: Money
) -> Money | None:
    if terms.minimum_percent is None:
        return None
    share = round_to_unit(billed.amount * terms.minimum_percent / 100, billed.unit)
    left = min(max(share - paid_since.amount, Decimal(0)), to_pay.amount)
    return Money(left, billed.unit)
