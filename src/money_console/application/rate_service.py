from __future__ import annotations

from datetime import UTC, date, datetime
from decimal import Decimal

from money_console.application.dto import ConversionDTO, ExchangeRateDTO
from money_console.application.errors import (
    ExternalRatesDisabledError,
    NotFoundError,
    ValidationError,
)
from money_console.application.ports import RateFetchResult, RateProvider, UnitOfWorkFactory
from money_console.domain.conversion_service import CurrencyConversionService
from money_console.domain.enums import CurrencyUnit
from money_console.domain.exchange_rate import ExchangeRate
from money_console.domain.money import Money
from money_console.domain.rate_snapshot import RateSnapshot


class RateService:
    """Exchange rate use cases. `provider` is None when external queries are disabled."""

    def __init__(self, uow_factory: UnitOfWorkFactory, provider: RateProvider | None) -> None:
        self._uow_factory = uow_factory
        self._provider = provider

    @property
    def external_rates_enabled(self) -> bool:
        return self._provider is not None

    def register_manual(
        self,
        rate_type: CurrencyUnit,
        value_clp: Decimal,
        effective_date: date,
        source: str = "manual",
    ) -> ExchangeRateDTO:
        return self._register(
            ExchangeRate(
                rate_type=rate_type,
                value_clp=value_clp,
                effective_date=effective_date,
                fetched_at=datetime.now(UTC),
                source=source,
                is_manual=True,
            )
        )

    def fetch_external(self, rate_type: CurrencyUnit, target_date: date) -> RateFetchResult:
        """Query the external provider without storing anything, so the user can review it."""
        if self._provider is None:
            raise ExternalRatesDisabledError(
                "La consulta de tasas en línea está desactivada en los ajustes."
            )
        return self._provider.fetch_rate(rate_type, target_date)

    def register_fetched(self, result: RateFetchResult) -> ExchangeRateDTO:
        """Store a rate returned by fetch_external once the user confirms it."""
        return self._register(
            ExchangeRate(
                rate_type=result.rate_type,
                value_clp=result.value_clp,
                effective_date=result.effective_date,
                fetched_at=result.fetched_at,
                source=result.source,
                is_manual=False,
            )
        )

    def get_effective(self, rate_type: CurrencyUnit, on_date: date) -> ExchangeRateDTO | None:
        with self._uow_factory() as uow:
            rate = uow.rates.get_effective_rate(rate_type, on_date)
        return ExchangeRateDTO.from_entity(rate) if rate else None

    def list_all(self, *, rate_type: CurrencyUnit | None = None) -> tuple[ExchangeRateDTO, ...]:
        with self._uow_factory() as uow:
            return tuple(
                ExchangeRateDTO.from_entity(rate)
                for rate in uow.rates.list_all(rate_type=rate_type)
            )

    def convert(self, amount: Money, target: CurrencyUnit, on_date: date) -> ConversionDTO:
        """Convert between CLP and USD/UF with the rate in force on the given date."""
        if (amount.unit is CurrencyUnit.CLP) is (target is CurrencyUnit.CLP):
            raise ValidationError("Solo se puede convertir entre CLP y USD, o entre CLP y UF.")
        rate_type = target if amount.unit is CurrencyUnit.CLP else amount.unit
        with self._uow_factory() as uow:
            rate = uow.rates.get_effective_rate(rate_type, on_date)
        if rate is None:
            raise NotFoundError(
                f"No hay una tasa {rate_type.value} vigente al {on_date:%d-%m-%Y}. "
                "Registra una primero."
            )
        return ConversionDTO(
            original=amount,
            converted=CurrencyConversionService.convert(amount, target, rate),
            rate=RateSnapshot(
                exchange_rate_id=rate.id,
                rate_type=rate.rate_type,
                value_clp=rate.value_clp,
                effective_date=rate.effective_date,
                fetched_at=rate.fetched_at,
                source=rate.source,
                is_manual=rate.is_manual,
            ),
        )

    def _register(self, rate: ExchangeRate) -> ExchangeRateDTO:
        with self._uow_factory() as uow:
            saved = uow.rates.save(rate)
            uow.commit()
        return ExchangeRateDTO.from_entity(saved)
