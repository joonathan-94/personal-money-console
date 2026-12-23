from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal

from money_console.domain.enums import CurrencyUnit


@dataclass(frozen=True, slots=True)
class RateSnapshot:
    exchange_rate_id: int
    rate_type: CurrencyUnit
    value_clp: Decimal
    effective_date: date
    fetched_at: datetime
    source: str
    is_manual: bool
