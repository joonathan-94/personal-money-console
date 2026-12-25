"""Spanish labels plus Chilean number and date formats."""

from __future__ import annotations

import re
from collections.abc import Collection
from datetime import date
from decimal import ROUND_DOWN, Decimal

from money_console.domain.enums import (
    AccountNature,
    AccountType,
    KakeiboGroup,
    MovementDirection,
    MovementKind,
)
from money_console.domain.money import CurrencyUnit, Money
from money_console.domain.period import Period

ACCOUNT_TYPE_LABELS = {
    AccountType.CHECKING: "Cuenta corriente / vista",
    AccountType.CASH: "Efectivo",
    AccountType.SAVINGS: "Ahorro",
    AccountType.CREDIT: "Tarjeta de crédito",
    AccountType.OTHER: "Otra",
}
ACCOUNT_NATURE_LABELS = {
    AccountNature.ASSET: "Activo (dinero que tienes)",
    AccountNature.LIABILITY: "Pasivo (dinero que debes)",
}
KAKEIBO_GROUP_LABELS = {
    KakeiboGroup.SURVIVAL: "Supervivencia",
    KakeiboGroup.OPTIONAL: "Opcional",
    KakeiboGroup.CULTURE: "Cultura",
    KakeiboGroup.EXTRA: "Extra",
}
MOVEMENT_KIND_LABELS = {
    MovementKind.INCOME: "Ingreso",
    MovementKind.EXPENSE: "Gasto",
    MovementKind.ADJUSTMENT: "Ajuste",
    MovementKind.TRANSFER_OUT: "Transferencia enviada",
    MovementKind.TRANSFER_IN: "Transferencia recibida",
}
CURRENCY_LABELS = {
    CurrencyUnit.CLP: "CLP (pesos)",
    CurrencyUnit.USD: "USD (dólares)",
    CurrencyUnit.UF: "UF",
}

MONTH_NAMES = (
    "enero",
    "febrero",
    "marzo",
    "abril",
    "mayo",
    "junio",
    "julio",
    "agosto",
    "septiembre",
    "octubre",
    "noviembre",
    "diciembre",
)

DATE_FORMAT = "%d-%m-%Y"
_NUMBER = re.compile(r"-?(\d{1,3}(\.\d{3})+|\d+)(,\d+)?")


class InputError(ValueError):
    """Raised when the text typed by the user cannot be understood."""


def parse_decimal(text: str) -> Decimal:
    """Parse a number written with dots for thousands and a comma for decimals."""
    cleaned = re.sub(r"\s|\$|USD|UF|CLP", "", text, flags=re.IGNORECASE)
    if not cleaned:
        raise InputError("Escribe un monto.")
    if not _NUMBER.fullmatch(cleaned):
        raise InputError(
            f"'{text.strip()}' no es un monto válido. "
            "Usa punto para los miles y coma para los decimales: 1.234,56"
        )
    return Decimal(cleaned.replace(".", "").replace(",", "."))


def format_decimal(value: Decimal, min_decimals: int = 0) -> str:
    """Format a number the Chilean way, keeping every significant decimal."""
    integer, _, fraction = f"{abs(value):,f}".partition(".")
    fraction = fraction.rstrip("0").ljust(min_decimals, "0")
    sign = "-" if value < 0 else ""
    return sign + integer.replace(",", ".") + (f",{fraction}" if fraction else "")


def format_date(value: date) -> str:
    return value.strftime(DATE_FORMAT)


def format_period(period: Period) -> str:
    return f"{MONTH_NAMES[period.month - 1]} de {period.year}"


def format_percent(value: Decimal) -> str:
    """Round down, so 99,96 % never looks complete."""
    return f"{format_decimal(value.quantize(Decimal('0.1'), rounding=ROUND_DOWN))} %"


def format_compact(value: float) -> str:
    """Short form for chart axes: 1.500, 20 mil, 1,5 M."""
    for size, suffix in ((1_000_000_000, " mil M"), (1_000_000, " M"), (10_000, " mil")):
        if abs(value) >= size:
            scaled = value / (1_000 if size == 10_000 else size)
            return f"{format_decimal(Decimal(f'{scaled:.1f}'))}{suffix}"
    return format_decimal(Decimal(f"{value:.2f}"))


def missing_rates_notice(units: Collection[CurrencyUnit]) -> str:
    return (
        f"Faltan montos en {' y '.join(sorted(units))} porque no hay una tasa para su fecha. "
        "Regístrala en la sección Tasas."
    )


def format_signed(amount: Money, direction: MovementDirection) -> str:
    return f"+{amount}" if direction is MovementDirection.INFLOW else f"-{amount}"
