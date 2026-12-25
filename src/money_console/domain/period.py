from __future__ import annotations

import re
from calendar import monthrange
from dataclasses import dataclass
from datetime import date, datetime
from zoneinfo import ZoneInfo

from money_console.domain.enums import DomainError

BUSINESS_TIMEZONE = "America/Santiago"
_FORMAT = re.compile(r"(\d{4})-(\d{2})")


class PeriodError(DomainError):
    """Raised when a period is not a valid month."""


def business_today() -> date:
    return datetime.now(ZoneInfo(BUSINESS_TIMEZONE)).date()


@dataclass(frozen=True, order=True, slots=True)
class Period:
    """A calendar month, written as YYYY-MM."""

    year: int
    month: int

    def __post_init__(self) -> None:
        if not (1 <= self.year <= 9999 and 1 <= self.month <= 12):
            raise PeriodError("El período debe ser un mes válido.")

    @classmethod
    def parse(cls, text: str) -> Period:
        match = _FORMAT.fullmatch(text)
        if match is None:
            raise PeriodError(f"'{text}' no es un período válido. Usa el formato AAAA-MM.")
        return cls(int(match[1]), int(match[2]))

    @classmethod
    def current(cls) -> Period:
        today = business_today()
        return cls(today.year, today.month)

    @property
    def start(self) -> date:
        return date(self.year, self.month, 1)

    @property
    def end(self) -> date:
        return date(self.year, self.month, monthrange(self.year, self.month)[1])

    def shift(self, months: int) -> Period:
        years, month_index = divmod(self.year * 12 + self.month - 1 + months, 12)
        return Period(years, month_index + 1)

    def __str__(self) -> str:
        return f"{self.year:04d}-{self.month:02d}"
