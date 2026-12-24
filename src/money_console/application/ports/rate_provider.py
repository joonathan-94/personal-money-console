from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal

from money_console.domain.enums import CurrencyUnit


class RateProviderError(Exception):
    """Raised when fetching external exchange rates fails."""


@dataclass(frozen=True, slots=True)
class RateFetchResult:
    rate_type: CurrencyUnit
    value_clp: Decimal
    effective_date: date
    fetched_at: datetime
    source: str


class RateProvider(ABC):
    @abstractmethod
    def fetch_rate(self, rate_type: CurrencyUnit, target_date: date) -> RateFetchResult:
        """Fetch exchange rate for given currency unit and target date."""
