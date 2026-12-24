from __future__ import annotations

from money_console.domain.exchange_rate import ExchangeRate
from money_console.domain.money import CurrencyUnit, Money, MoneyError, round_to_unit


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
            clp_amount = round_to_unit(amount.amount * rate.value_clp, CurrencyUnit.CLP)
            return Money(clp_amount, CurrencyUnit.CLP)

        # From CLP to foreign currency (USD or UF)
        if amount.unit == CurrencyUnit.CLP and target_unit in (CurrencyUnit.USD, CurrencyUnit.UF):
            if target_unit != rate.rate_type:
                raise MoneyError(
                    f"Rate type {rate.rate_type.value} does not match "
                    f"target unit {target_unit.value}"
                )
            converted = round_to_unit(amount.amount / rate.value_clp, target_unit)
            return Money(converted, target_unit)

        raise MoneyError(
            f"Direct conversion between {amount.unit.value} and {target_unit.value} not supported."
        )
