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
KAKEIBO_GROUP_HINTS = {
    KakeiboGroup.SURVIVAL: "Lo indispensable para vivir: vivienda, comida, transporte y salud.",
    KakeiboGroup.OPTIONAL: "Lo que eliges y podrías evitar: salidas, compras y antojos.",
    KakeiboGroup.CULTURE: "Lo que te enseña o enriquece: libros, cursos y espectáculos.",
    KakeiboGroup.EXTRA: "Lo que no ocurre todos los meses: regalos, reparaciones e imprevistos.",
}
MOVEMENT_KIND_LABELS = {
    MovementKind.INCOME: "Ingreso",
    MovementKind.EXPENSE: "Gasto",
    MovementKind.ADJUSTMENT: "Ajuste",
    MovementKind.TRANSFER_OUT: "Transferencia enviada",
    MovementKind.TRANSFER_IN: "Transferencia recibida",
}
