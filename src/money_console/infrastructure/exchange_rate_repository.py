from __future__ import annotations

from collections.abc import Sequence
from datetime import date, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from money_console.domain.exchange_rate import ExchangeRate
from money_console.domain.money import CurrencyUnit
from money_console.infrastructure.audit import (
    AuditAction,
    AuditEvent,
    record_audit_event,
)
from money_console.infrastructure.models import ExchangeRate as DBExchangeRate


class ExchangeRateRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def save(
        self,
        rate: ExchangeRate,
        *,
        audit_action: AuditAction = AuditAction.CREATE,
    ) -> ExchangeRate:
        db_rate = self._session.get(DBExchangeRate, rate.id) if rate.id else None

        if db_rate is None:
            db_rate = DBExchangeRate(
                uuid=rate.uuid,
                rate_type=rate.rate_type.value,
                value_clp=rate.value_clp,
                effective_date=rate.effective_date,
                fetched_at=rate.fetched_at,
                source=rate.source,
                is_manual=rate.is_manual,
                created_at=rate.created_at,
            )
            self._session.add(db_rate)
            self._session.flush()
            rate = ExchangeRate(
                id=db_rate.id,
                uuid=db_rate.uuid,
                rate_type=CurrencyUnit(db_rate.rate_type),
                value_clp=db_rate.value_clp,
                effective_date=db_rate.effective_date,
                fetched_at=db_rate.fetched_at,
                source=db_rate.source,
                is_manual=db_rate.is_manual,
                created_at=db_rate.created_at,
            )
            record_audit_event(
                self._session,
                AuditEvent(
                    entity_type="ExchangeRate",
                    entity_id=rate.id,
                    entity_uuid=rate.uuid,
                    action=audit_action,
                    summary=(
                        f"Recorded {rate.rate_type.value} rate of "
                        f"{rate.value_clp} CLP effective {rate.effective_date} "
                        f"(source: {rate.source})."
                    ),
                ),
            )
        else:
            raise RuntimeError("ExchangeRate entities are immutable and cannot be updated.")
        return rate

    def get_by_id(self, rate_id: int) -> ExchangeRate | None:
        db_rate = self._session.get(DBExchangeRate, rate_id)
        return self._to_domain(db_rate) if db_rate else None

    def get_effective_rate(
        self,
        rate_type: CurrencyUnit,
        target_date: datetime | date,
    ) -> ExchangeRate | None:
        stmt = (
            select(DBExchangeRate)
            .where(
                DBExchangeRate.rate_type == rate_type.value,
                DBExchangeRate.effective_date <= target_date,
            )
            .order_by(
                DBExchangeRate.effective_date.desc(),
                DBExchangeRate.fetched_at.desc(),
                DBExchangeRate.id.desc(),
            )
            .limit(1)
        )
        db_rate = self._session.scalar(stmt)
        return self._to_domain(db_rate) if db_rate else None

    def list_all(self, *, rate_type: CurrencyUnit | None = None) -> Sequence[ExchangeRate]:
        stmt = select(DBExchangeRate).order_by(
            DBExchangeRate.effective_date.desc(),
            DBExchangeRate.fetched_at.desc(),
            DBExchangeRate.id.desc(),
        )
        if rate_type is not None:
            stmt = stmt.where(DBExchangeRate.rate_type == rate_type.value)
        db_rates = self._session.scalars(stmt).all()
        return [self._to_domain(db) for db in db_rates]

    @staticmethod
    def _to_domain(db: DBExchangeRate) -> ExchangeRate:
        return ExchangeRate(
            id=db.id,
            uuid=db.uuid,
            rate_type=CurrencyUnit(db.rate_type),
            value_clp=db.value_clp,
            effective_date=db.effective_date,
            fetched_at=db.fetched_at,
            source=db.source,
            is_manual=db.is_manual,
            created_at=db.created_at,
        )
