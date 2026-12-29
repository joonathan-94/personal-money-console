"""Spanish labels plus Chilean number and date formats."""

from __future__ import annotations

import re
from collections.abc import Collection
from decimal import ROUND_DOWN, Decimal

from money_console.application.labels import ACCOUNT_TYPE_LABELS as ACCOUNT_TYPE_LABELS
from money_console.application.labels import KAKEIBO_GROUP_HINTS as KAKEIBO_GROUP_HINTS
from money_console.application.labels import KAKEIBO_GROUP_LABELS as KAKEIBO_GROUP_LABELS
from money_console.application.labels import MOVEMENT_KIND_LABELS as MOVEMENT_KIND_LABELS
from money_console.application.labels import format_date as format_date
from money_console.domain.enums import (
    AccountNature,
    Frequency,
    MovementDirection,
    RecurringKind,
)
from money_console.domain.money import CurrencyUnit, Money
from money_console.domain.period import Period

ACCOUNT_NATURE_LABELS = {
    AccountNature.ASSET: "Dinero que tienes",
    AccountNature.LIABILITY: "Dinero que debes",
}
CURRENCY_LABELS = {
    CurrencyUnit.CLP: "CLP (pesos)",
    CurrencyUnit.USD: "USD (dólares)",
    CurrencyUnit.UF: "UF",
}
RECURRING_KIND_LABELS = {
    RecurringKind.EXPENSE: "Gasto",
    RecurringKind.INCOME: "Ingreso",
    RecurringKind.TRANSFER: "Transferencia",
}
DIRECTION_LABELS = {
    MovementDirection.INFLOW: "Aumenta el saldo",
    MovementDirection.OUTFLOW: "Disminuye el saldo",
}
FREQUENCY_LABELS = {
    Frequency.WEEKLY: "Cada semana",
    Frequency.MONTHLY: "Cada mes",
    Frequency.YEARLY: "Cada año",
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

WEEKDAY_NAMES = ("lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo")

_NUMBER = re.compile(r"-?(\d{1,3}(\.\d{3})+|\d+)(,\d+)?")


class InputError(ValueError):
    """Raised when the text typed by the user cannot be understood.

    `field` is the widget to correct, when it is only one.
    """

    def __init__(self, message: str, field: object = None) -> None:
        super().__init__(message)
        self.field = field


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


def format_count(value: int) -> str:
    return format_decimal(Decimal(value))


def format_days_left(days: int) -> str:
    """Say how far a date is, such as «Hoy», «En 3 días» or «Atrasado 1 día»."""
    if days in (0, 1):
        return ("Hoy", "Mañana")[days]
    unit = "día" if abs(days) == 1 else "días"
    return f"En {days} {unit}" if days > 0 else f"Atrasado {-days} {unit}"


def format_period(period: Period) -> str:
    return f"{MONTH_NAMES[period.month - 1]} de {period.year}"


def format_percent(value: Decimal) -> str:
    """Round down, so 99,96 % never looks complete."""
    return f"{format_decimal(value.quantize(Decimal('0.1'), rounding=ROUND_DOWN))} %"


def format_months(value: Decimal) -> str:
    """Round down, so a cushion never looks longer than it is."""
    if value >= 100:
        return "Más de 99 meses"
    months = value.quantize(Decimal("0.1"), rounding=ROUND_DOWN)
    return f"{format_decimal(months)} {'mes' if months == 1 else 'meses'}"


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
