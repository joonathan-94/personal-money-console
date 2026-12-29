"""How the history is told: what happened, to which record and what the record said."""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from datetime import date, datetime
from decimal import Decimal
from typing import NamedTuple

from money_console.application.ports import ActivityRecord, FieldChange
from money_console.domain.enums import (
    AllocationDirection,
    AuditAction,
    BudgetStatus,
    GoalStatus,
    ResolutionStatus,
)
from money_console.domain.period import Period
from money_console.presentation.formatting import (
    ACCOUNT_TYPE_LABELS,
    DIRECTION_LABELS,
    FREQUENCY_LABELS,
    KAKEIBO_GROUP_LABELS,
    MOVEMENT_KIND_LABELS,
    RECURRING_KIND_LABELS,
    format_date,
    format_decimal,
    format_period,
)

RECORD_LABELS: Mapping[str, str] = {
    "Movement": "Movimiento",
    "Transfer": "Transferencia",
    "Account": "Cuenta",
    "Category": "Categoría",
    "Tag": "Etiqueta",
    "Budget": "Presupuesto",
    "SavingsGoal": "Meta",
    "GoalAllocation": "Aporte o retiro",
    "RecurringItem": "Recurrente",
    "RecurringDate": "Fecha de un recurrente",
    "MonthlyPlan": "Plan del mes",
    "KakeiboReview": "Revisión",
    "ExchangeRate": "Tasa",
    "Backup": "Respaldo",
}
MOVEMENT_TYPES = ("Movement", "Transfer")
# The ones that a section shows together are also looked for together.
TYPE_FILTERS: Mapping[tuple[str, ...], str] = {
    (): "Todas las secciones",
    MOVEMENT_TYPES: "Movimientos y transferencias",
    ("Account",): "Cuentas",
    ("Budget",): "Presupuestos",
    ("SavingsGoal", "GoalAllocation"): "Metas y aportes",
    ("RecurringItem", "RecurringDate"): "Recurrentes",
    ("MonthlyPlan", "KakeiboReview"): "Planes y revisiones",
    ("Category", "Tag"): "Categorías y etiquetas",
    ("ExchangeRate",): "Tasas",
    ("Backup",): "Respaldos restaurados",
}
ACTION_LABELS: Mapping[AuditAction, str] = {
    AuditAction.CREATE: "Creado",
    AuditAction.UPDATE: "Modificado",
    AuditAction.DELETE: "Eliminado",
    AuditAction.SOFT_DELETE: "Eliminado",
    AuditAction.RESTORE: "Restaurado",
    AuditAction.DEACTIVATE: "Desactivado",
    AuditAction.ARCHIVE: "Archivado",
    AuditAction.IMPORT: "Importado",
    AuditAction.RESTORE_BACKUP: "Restaurado",
}
CREATIONS = (AuditAction.CREATE, AuditAction.IMPORT)
DELETIONS = (AuditAction.DELETE, AuditAction.SOFT_DELETE)
ACTION_FILTERS: Mapping[tuple[AuditAction, ...], str] = {
    (): "Todo",
    CREATIONS: "Creado",
    tuple(a for a in AuditAction if a not in (*CREATIONS, *DELETIONS)): "Modificado",
    DELETIONS: "Eliminado",
}

_WORDS: Mapping[str, str] = {
    **{
        word.value: label
        for labels in (
            RECURRING_KIND_LABELS,
            MOVEMENT_KIND_LABELS,
            KAKEIBO_GROUP_LABELS,
            ACCOUNT_TYPE_LABELS,
            FREQUENCY_LABELS,
            DIRECTION_LABELS,
        )
        for word, label in labels.items()
    },
    AllocationDirection.CONTRIBUTION.value: "Aporte",
    AllocationDirection.WITHDRAWAL.value: "Retiro",
    BudgetStatus.OPEN.value: "Abierto",
    BudgetStatus.CLOSED.value: "Cerrado",
    GoalStatus.ACTIVE.value: "En curso",
    GoalStatus.ACHIEVED.value: "Cumplida",
    GoalStatus.ARCHIVED.value: "Archivada",
    ResolutionStatus.CONFIRMED.value: "Confirmada",
    ResolutionStatus.SKIPPED.value: "Omitida",
    str(True): "Sí",
    str(False): "No",
}


def _word(value: str) -> str:
    return _WORDS.get(value, value)


def _day(value: str) -> str:
    return format_date(date.fromisoformat(value))


def _month(value: str) -> str:
    return format_period(Period.parse(value))


def _rate(value: str) -> str:
    return f"${format_decimal(Decimal(value.replace(',', '.')))}"


# What the user calls each field and how its value is shown, in the order they are read.
FIELDS: Mapping[str, tuple[str, Callable[[str], str]]] = {
    "name": ("Nombre", str),
    "item_id": ("Recurrente", str),
    "goal_id": ("Meta", str),
    "description": ("Descripción", str),
    "kind": ("Tipo", _word),
    "direction": ("Efecto", _word),
    "rate_type": ("Moneda", str),
    "value_clp": ("Valor en pesos", _rate),
    "amount": ("Monto", str),
    "source_amount": ("Monto enviado", str),
    "destination_amount": ("Monto recibido", str),
    "planned_amount": ("Límite", str),
    "closed_actual_amount": ("Gastado al cerrar", str),
    "target_amount": ("Objetivo", str),
    "expected_income": ("Ingresos esperados", str),
    "savings_target": ("Ahorro", str),
    "category_id": ("Categoría", str),
    "account_id": ("Cuenta", str),
    "from_account_id": ("Desde", str),
    "to_account_id": ("Hacia", str),
    "occurred_on": ("Fecha", _day),
    "due_on": ("Fecha", _day),
    "effective_date": ("Fecha", _day),
    "period": ("Mes", _month),
    "installments": ("Cuotas", str),
    "tags": ("Etiquetas", str),
    "note": ("Nota", str),
    "account_type": ("Tipo", _word),
    "kakeibo_group": ("Grupo", _word),
    "frequency": ("Se repite", _word),
    "starts_on": ("Desde", _day),
    "ends_on": ("Hasta", _day),
    "target_date": ("Fecha objetivo", _day),
    "status": ("Estado", _word),
    "is_active": ("En uso", _word),
    "source": ("Fuente", str),
    "initial_balance": ("Saldo inicial", str),
    "initial_balance_date": ("Fecha del saldo inicial", _day),
    "credit_limit": ("Cupo", str),
    "closing_day": ("Día de corte", str),
    "due_day": ("Día de pago", str),
    "minimum_percent": ("Pago mínimo (%)", str),
    "reviewed_on": ("Fecha de la revisión", _day),
    "summary": ("Resumen del mes", str),
    "what_worked": ("Qué funcionó", str),
    "what_to_improve": ("Qué mejorar", str),
    "savings_reflection": ("Ahorro y próximos pasos", str),
}
_ORDER = {field: number for number, field in enumerate(FIELDS)}
# The fields that can say what a record is called, its amount and its date: the first it has.
_NAMES = ("name", "item_id", "goal_id", "description", "category_id", "kakeibo_group", "rate_type")
_AMOUNTS = (
    "amount",
    "source_amount",
    "planned_amount",
    "target_amount",
    "expected_income",
    "value_clp",
)
_DAYS = ("occurred_on", "due_on", "effective_date", "period")
# What helps to recognize something that was created or deleted.
_CONTEXT = (*_DAYS, "account_id", "category_id")
_NOTHING = "—"


class Detail(NamedTuple):
    """A field of the chosen event, as a row of a table."""

    id: str
    label: str
    before: str
    after: str
    is_muted: bool


def format_moment(moment: datetime) -> str:
    local = moment.astimezone()
    days = (date.today() - local.date()).days
    day = {0: "Hoy", 1: "Ayer"}.get(days, format_date(local.date()))
    return f"{day} {local:%H:%M}"


def kind_of(record: ActivityRecord) -> str:
    """Say what a record is; of a movement, whether it is an income or an expense."""
    kind = _said(record).get("kind") if record.entity_type == "Movement" else None
    return kind or RECORD_LABELS.get(record.entity_type, record.entity_type)


def name_of(record: ActivityRecord) -> str:
    said = _said(record)
    if record.entity_type == "Transfer" and "from_account_id" in said:
        return f"{said['from_account_id']} → {said['to_account_id']}"
    return _first(said, _NAMES)


def amount_of(record: ActivityRecord) -> str:
    return _first(_said(record), _AMOUNTS)


def describe_record(record: ActivityRecord) -> str:
    """Say in a line which record it was."""
    said = _said(record)
    parts = (kind_of(record), name_of(record), _first(said, _AMOUNTS), _first(said, _DAYS))
    return " · ".join(part for part in parts if part)


def describe_changes(record: ActivityRecord) -> str:
    """Say in a line what changed or, if there is nothing to compare, when and where it was."""
    if record.changes and record.action not in (*CREATIONS, *DELETIONS):
        return " · ".join(map(_describe_change, _in_order(record.changes)))
    said, name = _said(record), name_of(record)
    return " · ".join(said[field] for field in _CONTEXT if said.get(field, name) != name)


def list_details(record: ActivityRecord) -> list[Detail]:
    """Return everything the record said before and after, what changed first."""
    fields = _in_order(record.fields)
    return [_detail(record.action, field) for field in fields if field.is_change] + [
        _detail(record.action, field) for field in fields if not field.is_change
    ]


def _said(record: ActivityRecord) -> dict[str, str]:
    """Return what the record said after the event, or the last thing if it was deleted."""
    is_gone = record.action is AuditAction.DELETE
    return {
        field.field: _show(field.field, text)
        for field in record.fields
        if (text := field.before if is_gone else field.after) is not None
    }


def _first(said: Mapping[str, str], fields: Iterable[str]) -> str:
    return next((said[field] for field in fields if field in said), "")


def _in_order(fields: Iterable[FieldChange]) -> list[FieldChange]:
    return sorted(fields, key=lambda field: _ORDER.get(field.field, len(_ORDER)))


def _show(field: str, value: str) -> str:
    """Show a stored value as the rest of the application does."""
    try:
        return FIELDS[field][1](value)
    except (KeyError, ValueError, ArithmeticError):
        return value  # Written by another version.


def _label(field: str) -> str:
    return FIELDS[field][0] if field in FIELDS else field


def _describe_change(change: FieldChange) -> str:
    label = _label(change.field)
    if change.is_private:
        return f"{label}: cambió"
    before, after = (
        None if value is None else _show(change.field, value)
        for value in (change.before, change.after)
    )
    if after is None:
        return f"{label}: {before} (se quitó)"
    return f"{label}: {before or 'vacío'} → {after}"


def _detail(action: AuditAction, field: FieldChange) -> Detail:
    label = _label(field.field)
    if field.is_private:
        return Detail(field.field, label, "No se guarda", "Cambió", is_muted=False)
    before, after = (
        _NOTHING if value is None else _show(field.field, value)
        for value in (field.before, field.after)
    )
    if action in CREATIONS:
        return Detail(field.field, label, _NOTHING, after, is_muted=False)
    if action in DELETIONS:
        return Detail(field.field, label, before, _NOTHING, is_muted=False)
    if not field.is_change:
        after = "Sin cambios"
    return Detail(field.field, label, before, after, is_muted=not field.is_change)
