from __future__ import annotations

from decimal import Decimal

from money_console.domain.exchange_rate import ExchangeRate
from money_console.domain.money import CurrencyUnit, Money, MoneyError


class CurrencyConversionService:
    @staticmethod
    def convert(amount: Money, target_unit: CurrencyUnit, rate: ExchangeRate) -> Money:
        if amount.unit is target_unit:
            return amount

        if rate.rate_type != CurrencyUnit.UF and rate.rate_type != CurrencyUnit.USD:
            raise MoneyError(f"Invalid rate type for conversion: {rate.rate_type}")

        if amount.unit in (CurrencyUnit.USD, CurrencyUnit.UF) and target_unit == CurrencyUnit.CLP:
            if amount.unit != rate.rate_type:
                raise MoneyError(
                    f"Rate type {rate.rate_type.value} does not match "
                    f"amount unit {amount.unit.value}"
                )
            clp_amount = (amount.amount * rate.value_clp).quantize(Decimal("1"))
            return Money(clp_amount, CurrencyUnit.CLP)

        # From CLP to foreign currency (USD or UF)
        if amount.unit == CurrencyUnit.CLP and target_unit in (CurrencyUnit.USD, CurrencyUnit.UF):
            if target_unit != rate.rate_type:
                raise MoneyError(
                    f"Rate type {rate.rate_type.value} does not match "
                    f"target unit {target_unit.value}"
                )
            converted = amount.amount / rate.value_clp
            return Money(converted, target_unit)

        raise MoneyError(
            f"Direct conversion between {amount.unit.value} and {target_unit.value} not supported."
        )
