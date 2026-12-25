from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal

from money_console.domain.enums import CurrencyUnit
from money_console.domain.exchange_rate import ExchangeRate


@dataclass(frozen=True, slots=True)
class RateSnapshot:
    exchange_rate_id: int
    rate_type: CurrencyUnit
    value_clp: Decimal
    effective_date: date
    fetched_at: datetime
    source: str
    is_manual: bool

    @classmethod
    def from_rate(cls, rate: ExchangeRate) -> RateSnapshot:
        return cls(
            exchange_rate_id=rate.id,
            rate_type=rate.rate_type,
            value_clp=rate.value_clp,
            effective_date=rate.effective_date,
            fetched_at=rate.fetched_at,
            source=rate.source,
            is_manual=rate.is_manual,
        )
