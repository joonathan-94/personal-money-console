"""Income, expenses and transfers that repeat, and the dates on which they are proposed."""

from __future__ import annotations

from collections.abc import Collection, Iterator
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from itertools import count
from uuid import UUID, uuid4

from money_console.domain.enums import (
    DomainError,
    Frequency,
    RecurringKind,
    ResolutionStatus,
    parse_member,
)
from money_console.domain.money import Money
from money_console.domain.period import Period

# Dates nobody answered in a year are no longer proposed, so the list never grows forever.
MAX_DAYS_LATE = 366
_MONTHS = {Frequency.MONTHLY: 1, Frequency.YEARLY: 12}


class RecurringValidationError(DomainError):
    """Raised when a rule of a recurring item fails."""


@dataclass(slots=True)
class RecurringItem:
    """Something to register again and again, once the user confirms each date.

    `starts_on` sets the weekday or the day of the month. A month without that day uses its
    last one. `resumed_on` leaves out the dates that went by while the item was paused.
    """

    name: str
    kind: RecurringKind
    amount: Money
    account_id: int
    frequency: Frequency
    starts_on: date
    ends_on: date | None = None
    to_account_id: int | None = None
    category_id: int | None = None
    resumed_on: date | None = None
    is_active: bool = True
    id: int | None = None
    uuid: UUID = field(default_factory=uuid4)
    created_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    updated_at: datetime = field(default_factory=lambda: datetime.now(UTC))

    def __post_init__(self) -> None:
        self.kind = parse_member(RecurringKind, self.kind, RecurringValidationError)
        self.frequency = parse_member(Frequency, self.frequency, RecurringValidationError)
        self.name = self.name.strip()
        if not self.name:
            raise RecurringValidationError("Escribe un nombre, por ejemplo «Arriendo».")
        if len(self.name) > 120:
            raise RecurringValidationError("El nombre admite hasta 120 caracteres.")
        if not self.amount.is_positive:
            raise RecurringValidationError("El monto debe ser mayor que cero.")
        if self.ends_on is not None and self.ends_on < self.starts_on:
            raise RecurringValidationError(
                "La fecha de término no puede ser anterior a la próxima fecha."
            )
        self._check_references()

    def _check_references(self) -> None:
        if (self.category_id is not None) is not (self.kind is RecurringKind.EXPENSE):
            raise RecurringValidationError(
                "Un gasto requiere una categoría."
                if self.kind is RecurringKind.EXPENSE
                else "Solo los gastos llevan categoría."
            )
        if (self.to_account_id is not None) is not (self.kind is RecurringKind.TRANSFER):
            raise RecurringValidationError(
                "Elige la cuenta que recibe la transferencia."
                if self.kind is RecurringKind.TRANSFER
                else "Solo las transferencias llevan una segunda cuenta."
            )
        if self.to_account_id == self.account_id:
            raise RecurringValidationError("Elige dos cuentas distintas.")

    def dates_from(self, day: date) -> Iterator[date]:
        """Yield its dates since a day, one at a time: without an end, they never finish."""
        for number in count(self._first_number(day)):
            due_on = self._date(number)
            if self.ends_on is not None and due_on > self.ends_on:
                return
            yield due_on

    def open_dates(
        self, today: date, until: date, resolved: Collection[date] = ()
    ) -> Iterator[date]:
        """Yield the dates to answer up to a day, starting with the ones that are late."""
        for due_on in self.dates_from(self.first_open_day(today)):
            if due_on > until:
                return
            if due_on not in resolved:
                yield due_on

    def next_date(self, today: date, resolved: Collection[date] = ()) -> date | None:
        """Return the first date without an answer, or None when the item has finished."""
        dates = self.dates_from(self.first_open_day(today))
        return next((due_on for due_on in dates if due_on not in resolved), None)

    def first_open_day(self, today: date) -> date:
        """Return since when its dates are proposed."""
        if not self.is_active:
            return max(self.starts_on, today)
        return max(
            self.starts_on,
            self.resumed_on or self.starts_on,
            today - timedelta(days=MAX_DAYS_LATE),
        )

    def proposes(self, day: date, today: date) -> bool:
        return (
            self.is_active
            and day >= self.first_open_day(today)
            and next(self.dates_from(day), None) == day
        )

    def pause(self) -> None:
        self.is_active = False
        self.updated_at = datetime.now(UTC)

    def resume(self, today: date) -> None:
        self.is_active = True
        self.resumed_on = today
        self.updated_at = datetime.now(UTC)

    def _date(self, number: int) -> date:
        start = self.starts_on
        if self.frequency is Frequency.WEEKLY:
            return start + timedelta(weeks=number)
        # Always counted from the first date: a short month does not change the next ones.
        month = Period(start.year, start.month).shift(number * _MONTHS[self.frequency])
        return month.start.replace(day=min(start.day, month.end.day))

    def _first_number(self, day: date) -> int:
        """Return the position of the first date on or after a day."""
        start = self.starts_on
        if day <= start:
            return 0
        if self.frequency is Frequency.WEEKLY:
            return -(-(day - start).days // 7)
        months = (day.year - start.year) * 12 + day.month - start.month
        number = months // _MONTHS[self.frequency]
        return number if self._date(number) >= day else number + 1


@dataclass(slots=True)
class ResolvedDate:
    """What the user decided about one date, which is never proposed again."""

    item_id: int
    due_on: date
    status: ResolutionStatus
    movement_id: int | None = None
    transfer_id: int | None = None
    id: int | None = None
    uuid: UUID = field(default_factory=uuid4)
    created_at: datetime = field(default_factory=lambda: datetime.now(UTC))

    def __post_init__(self) -> None:
        self.status = parse_member(ResolutionStatus, self.status, RecurringValidationError)
        records = sum(value is not None for value in (self.movement_id, self.transfer_id))
        if records != (1 if self.status is ResolutionStatus.CONFIRMED else 0):
            raise RecurringValidationError(
                "Only a confirmed date refers to the movement or transfer it registered."
            )
