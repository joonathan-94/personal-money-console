from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal
from itertools import islice

import pytest

from money_console.domain.enums import CurrencyUnit, Frequency, RecurringKind, ResolutionStatus
from money_console.domain.money import Money
from money_console.domain.recurring import (
    RecurringItem,
    RecurringValidationError,
    ResolvedDate,
)


def item(frequency: Frequency, starts_on: date, **changes) -> RecurringItem:
    values = {
        "name": "Arriendo",
        "kind": RecurringKind.EXPENSE,
        "amount": Money(Decimal(385_000), CurrencyUnit.CLP),
        "account_id": 1,
        "category_id": 1,
        "frequency": frequency,
        "starts_on": starts_on,
    }
    return RecurringItem(**(values | changes))


def days(text: str) -> list[date]:
    return [date.fromisoformat(day) for day in text.split()]


@pytest.mark.parametrize(
    ("frequency", "starts_on", "since", "expected"),
    [
        # The 31st uses the last day of a short month and comes back to the 31st.
        ("MONTHLY", "2026-01-31", "2026-01-01", "2026-01-31 2026-02-28 2026-03-31 2026-04-30"),
        ("MONTHLY", "2026-01-31", "2026-02-28", "2026-02-28 2026-03-31 2026-04-30 2026-05-31"),
        ("MONTHLY", "2026-01-31", "2026-03-01", "2026-03-31 2026-04-30 2026-05-31 2026-06-30"),
        ("MONTHLY", "2027-12-30", "2028-01-31", "2028-02-29 2028-03-30 2028-04-30 2028-05-30"),
        ("MONTHLY", "2026-11-15", "2026-11-16", "2026-12-15 2027-01-15 2027-02-15 2027-03-15"),
        ("MONTHLY", "2026-11-15", "2026-12-15", "2026-12-15 2027-01-15 2027-02-15 2027-03-15"),
        # Weeks do not depend on months or years.
        ("WEEKLY", "2026-12-21", "2026-12-22", "2026-12-28 2027-01-04 2027-01-11 2027-01-18"),
        ("WEEKLY", "2026-12-21", "2027-01-04", "2027-01-04 2027-01-11 2027-01-18 2027-01-25"),
        # The 29th of February only exists in leap years.
        ("YEARLY", "2024-02-29", "2024-03-01", "2025-02-28 2026-02-28 2027-02-28 2028-02-29"),
        ("YEARLY", "2025-06-10", "2026-06-10", "2026-06-10 2027-06-10 2028-06-10 2029-06-10"),
    ],
)
def test_dates_of_each_frequency(frequency, starts_on, since, expected) -> None:
    dates = item(Frequency(frequency), date.fromisoformat(starts_on)).dates_from(
        date.fromisoformat(since)
    )
    assert list(islice(dates, 4)) == days(expected)


@pytest.mark.parametrize("frequency", Frequency)
@pytest.mark.parametrize("starts_on", days("2024-02-29 2025-12-31 2026-01-30"))
def test_starting_later_never_changes_the_dates(frequency, starts_on) -> None:
    repeated = item(frequency, starts_on, ends_on=date(2030, 12, 31))
    every_date = list(repeated.dates_from(starts_on))
    for number in range(0, 1500, 13):
        since = starts_on + timedelta(days=number)
        assert list(repeated.dates_from(since)) == [day for day in every_date if day >= since]


def test_the_end_is_included_and_finishes_the_dates() -> None:
    repeated = item(Frequency.MONTHLY, date(2026, 1, 5), ends_on=date(2026, 3, 5))
    assert list(repeated.dates_from(date(2026, 1, 1))) == days("2026-01-05 2026-02-05 2026-03-05")
    today = date(2026, 3, 5)
    assert repeated.next_date(today, days("2026-01-05 2026-02-05")) == today
    assert repeated.next_date(today, days("2026-01-05 2026-02-05 2026-03-05")) is None


def test_open_dates_are_the_late_ones_and_those_ahead_without_the_answered_ones() -> None:
    repeated = item(Frequency.MONTHLY, date(2026, 1, 31))
    dates = repeated.open_dates(date(2026, 4, 10), date(2026, 5, 31), days("2026-02-28"))
    assert list(dates) == days("2026-01-31 2026-03-31 2026-04-30 2026-05-31")


def test_dates_older_than_a_year_are_not_proposed() -> None:
    repeated = item(Frequency.YEARLY, date(2020, 6, 10))
    assert repeated.next_date(date(2026, 6, 10)) == date(2025, 6, 10)
    assert repeated.next_date(date(2026, 6, 12)) == date(2026, 6, 10)


def test_a_pause_leaves_no_dates_behind() -> None:
    repeated = item(Frequency.WEEKLY, date(2026, 1, 5))
    today = date(2026, 3, 4)
    repeated.pause()
    assert not repeated.proposes(date(2026, 3, 9), today)
    assert repeated.next_date(today) == date(2026, 3, 9)
    repeated.resume(today)
    assert repeated.next_date(date(2026, 3, 20)) == date(2026, 3, 9)
    assert repeated.proposes(date(2026, 3, 9), today)
    assert not repeated.proposes(date(2026, 3, 2), today), "It went by during the pause."
    assert not repeated.proposes(date(2026, 3, 10), today), "It is not one of its dates."


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"name": "  "}, "Escribe un nombre"),
        ({"name": "x" * 121}, "120 caracteres"),
        ({"amount": Money(Decimal(0), CurrencyUnit.CLP)}, "mayor que cero"),
        ({"ends_on": date(2026, 1, 4)}, "fecha de término"),
        ({"category_id": None}, "requiere una categoría"),
        ({"to_account_id": 2}, "segunda cuenta"),
        ({"kind": RecurringKind.INCOME}, "Solo los gastos"),
        ({"kind": RecurringKind.TRANSFER, "category_id": None}, "cuenta que recibe"),
        (
            {"kind": RecurringKind.TRANSFER, "category_id": None, "to_account_id": 1},
            "dos cuentas distintas",
        ),
        ({"frequency": "DAILY"}, "Invalid Frequency"),
    ],
)
def test_invalid_items(changes, message) -> None:
    with pytest.raises(RecurringValidationError, match=message):
        item(**{"frequency": Frequency.MONTHLY, "starts_on": date(2026, 1, 5)} | changes)


def test_only_a_confirmed_date_refers_to_what_it_registered() -> None:
    day = date(2026, 1, 5)
    ResolvedDate(1, day, ResolutionStatus.SKIPPED)
    ResolvedDate(1, day, ResolutionStatus.CONFIRMED, transfer_id=3)
    for status, records in (
        (ResolutionStatus.SKIPPED, {"movement_id": 3}),
        (ResolutionStatus.CONFIRMED, {}),
        (ResolutionStatus.CONFIRMED, {"movement_id": 3, "transfer_id": 3}),
    ):
        with pytest.raises(RecurringValidationError):
            ResolvedDate(1, day, status, **records)
