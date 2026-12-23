from __future__ import annotations

from datetime import UTC, date, datetime
from decimal import Decimal

import pytest
from sqlalchemy.orm import Session

from money_console.domain.enums import CurrencyUnit
from money_console.domain.exchange_rate import ExchangeRate
from money_console.infrastructure.exchange_rate_repository import ExchangeRateRepository


@pytest.mark.integration
def test_exchange_rate_repository_and_effective_resolution(db_session: Session) -> None:
    repo = ExchangeRateRepository(db_session)

    r1 = ExchangeRate(
        rate_type=CurrencyUnit.USD,
        value_clp=Decimal("900.00"),
        effective_date=date(2026, 11, 1),
        fetched_at=datetime(2026, 11, 1, 10, 0, tzinfo=UTC),
        source="manual",
        is_manual=True,
    )
    r2 = ExchangeRate(
        rate_type=CurrencyUnit.USD,
        value_clp=Decimal("920.00"),
        effective_date=date(2026, 11, 15),
        fetched_at=datetime(2026, 11, 15, 10, 0, tzinfo=UTC),
        source="mindicador.cl",
        is_manual=False,
    )
    r3 = ExchangeRate(
        rate_type=CurrencyUnit.USD,
        value_clp=Decimal("915.00"),
        effective_date=date(2026, 11, 15),
        fetched_at=datetime(2026, 11, 15, 12, 0, tzinfo=UTC),
        source="manual",
        is_manual=True,
    )

    repo.save(r1)
    repo.save(r2)
    repo.save(r3)

    # Resolution for date before any rate
    assert repo.get_effective_rate(CurrencyUnit.USD, date(2025, 1, 1)) is None

    # Resolution for Nov 10 (should pick r1)
    eff1 = repo.get_effective_rate(CurrencyUnit.USD, date(2026, 11, 10))
    assert eff1 is not None
    assert eff1.value_clp == Decimal("900.00")

    # Resolution for Nov 20 (Nov 15 tie break between r2 and r3: r3 has later fetched_at)
    eff2 = repo.get_effective_rate(CurrencyUnit.USD, date(2026, 11, 20))
    assert eff2 is not None
    assert eff2.value_clp == Decimal("915.00")
    assert eff2.source == "manual"
