"""Spanish names of the domain values, shared by the screens and the CSV files."""

from __future__ import annotations

from money_console.domain.enums import (
    AccountType,
    KakeiboGroup,
    MovementKind,
)

ACCOUNT_TYPE_LABELS = {
    AccountType.CHECKING: "Cuenta corriente / vista",
    AccountType.CASH: "Efectivo",
    AccountType.SAVINGS: "Ahorro",
    AccountType.CREDIT: "Tarjeta de crédito",
    AccountType.OTHER: "Otra",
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
