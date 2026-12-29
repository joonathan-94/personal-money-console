"""History of what the user has done and of who signed in."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from PySide6.QtCore import QSize, Qt
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from money_console.application import AppServices
from money_console.application.activity_service import ACTIVITY_PAGE, ActivityPage
from money_console.application.ports import ActivityFilter, ActivityRecord, FieldChange
from money_console.application.ports.user_store import AccessEvent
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
    FREQUENCY_LABELS,
    KAKEIBO_GROUP_LABELS,
    MOVEMENT_KIND_LABELS,
    RECURRING_KIND_LABELS,
    format_date,
    format_decimal,
    format_period,
)
from money_console.presentation.help import add_help_key
from money_console.presentation.palettes import Tone
from money_console.presentation.task_runner import Task, TaskRunner
from money_console.presentation.theme import ToneLabel
from money_console.presentation.widgets import (
    ChoiceBox,
    Column,
    RecordTable,
    Tabs,
    show_failure,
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
TYPE_FILTERS: Mapping[tuple[str, ...], str] = {
    (): "Todo",
    ("Movement",): "Movimientos",
    ("Transfer",): "Transferencias",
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
ACTION_FILTERS: Mapping[tuple[AuditAction, ...], str] = {
    (): "Todas las acciones",
    (AuditAction.CREATE, AuditAction.IMPORT): "Lo que se creó",
    (
        AuditAction.UPDATE,
        AuditAction.RESTORE,
        AuditAction.DEACTIVATE,
        AuditAction.ARCHIVE,
    ): "Lo que cambió",
    (AuditAction.DELETE, AuditAction.SOFT_DELETE): "Lo que se eliminó",
}
DELETIONS = (AuditAction.DELETE, AuditAction.SOFT_DELETE)
FIELD_LABELS: Mapping[str, str] = {
    "name": "Nombre",
    "amount": "Monto",
    "initial_balance": "Saldo inicial",
    "planned_amount": "Límite",
    "target_amount": "Objetivo",
    "expected_income": "Ingresos esperados",
    "savings_target": "Ahorro",
    "source_amount": "Monto enviado",
    "destination_amount": "Monto recibido",
    "account_id": "Cuenta",
    "from_account_id": "Desde",
    "to_account_id": "Hacia",
    "category_id": "Categoría",
    "description": "Descripción",
    "note": "Nota",
    "account_type": "Tipo",
    "kakeibo_group": "Grupo",
    "kind": "Tipo",
    "frequency": "Se repite",
    "status": "Estado",
    "occurred_on": "Fecha",
    "initial_balance_date": "Fecha del saldo inicial",
    "target_date": "Fecha objetivo",
    "starts_on": "Desde",
    "ends_on": "Hasta",
    "reviewed_on": "Fecha de la revisión",
    "closing_day": "Día de corte",
    "due_day": "Día de pago",
    "credit_limit": "Cupo",
    "minimum_percent": "Pago mínimo (%)",
    "installments": "Cuotas",
    "summary": "Resumen del mes",
    "what_worked": "Qué funcionó",
    "what_to_improve": "Qué mejorar",
    "savings_reflection": "Ahorro y próximos pasos",
}
_WORDS: Mapping[str, str] = {
    **{kind.value: label for kind, label in RECURRING_KIND_LABELS.items()},
    **{kind.value: label for kind, label in MOVEMENT_KIND_LABELS.items()},
    **{group.value: label for group, label in KAKEIBO_GROUP_LABELS.items()},
    **{kind.value: label for kind, label in ACCOUNT_TYPE_LABELS.items()},
    **{frequency.value: label for frequency, label in FREQUENCY_LABELS.items()},
    AllocationDirection.CONTRIBUTION.value: "Aporte",
    AllocationDirection.WITHDRAWAL.value: "Retiro",
    BudgetStatus.OPEN.value: "Abierto",
    BudgetStatus.CLOSED.value: "Cerrado",
    GoalStatus.ACTIVE.value: "En curso",
    GoalStatus.ACHIEVED.value: "Cumplida",
    GoalStatus.ARCHIVED.value: "Archivada",
    ResolutionStatus.CONFIRMED.value: "Confirmada",
    ResolutionStatus.SKIPPED.value: "Omitida",
}
ACCESS_LABELS: Mapping[str, str] = {
    "LOGIN": "Entró o desbloqueó la aplicación",
    "LOGIN_FAILED": "Intento fallido de entrar",
    "PASSWORD_CHANGED": "Cambió su contraseña",
    "PASSWORD_CHANGE_FAILED": "Intento fallido de cambiar la contraseña",
    "RECOVERY": "Recuperó el acceso con su código",
    "RECOVERY_FAILED": "Código de recuperación incorrecto",
    "USER_CREATED": "Usuario creado",
    "PASSWORD_RESET": "Contraseña restablecida por un administrador",
    "UNLOCKED": "Desbloqueado por un administrador",
    "ENABLED": "Usuario activado",
    "DISABLED": "Usuario desactivado",
    "ROLE_ADMIN": "Ahora es administrador",
    "ROLE_USER": "Ya no es administrador",
}
SIZE = QSize(900, 560)


def format_moment(moment: datetime) -> str:
    return f"{moment.astimezone():%d-%m-%Y %H:%M}"


def _format_day(day: str) -> str:
    return format_period(Period.parse(day)) if len(day) == 7 else _format_value(day)


def _format_value(value: str) -> str:
    """Show a stored value as the rest of the application does."""
    try:
        return format_date(date.fromisoformat(value))
    except ValueError:
        return _WORDS.get(value, value)


def describe_record(record: ActivityRecord) -> str:
    """Say which record it was: its name, its amount and its date, when it has them."""
    subject = record.subject
    if subject is None:
        kept = {change.field: change.before for change in record.changes}
        name = kept.get("name") or kept.get("description") or kept.get("category_id")
        return name or ("" if record.entity_type == "Backup" else "Ya no existe")
    parts = [subject.name or ""]
    if record.entity_type == "ExchangeRate":
        parts.append(f"${format_decimal(Decimal(subject.kind))}")
    elif subject.kind and record.entity_type != "Transfer":
        parts.insert(0, _WORDS.get(subject.kind, subject.kind))
    if subject.amount is not None:
        parts.append(str(subject.amount))
    if subject.day:
        parts.append(_format_day(subject.day))
    return " · ".join(part for part in parts if part)


def describe_change(change: FieldChange) -> str:
    label = FIELD_LABELS.get(change.field, change.field)
    if change.is_private:
        return f"{label}: cambió"
    before, after = (
        None if value is None else _format_value(value) for value in (change.before, change.after)
    )
    if after is None:
        return f"{label}: {before} (se quitó)"
    return f"{label}: {before or 'vacío'} → {after}"


def describe_changes(record: ActivityRecord) -> str:
    if record.action is AuditAction.DELETE:
        return " · ".join(
            f"{FIELD_LABELS.get(c.field, c.field)}: {_format_value(c.before)}"
            for c in record.changes
            if c.before
        )
    return " · ".join(describe_change(change) for change in record.changes)


class ActivityDialog(QDialog):
    """Everything the user did, or what happened to one record; nothing here can be changed."""

    help_topic = "historial"

    def __init__(
        self,
        services: AppServices,
        runner: TaskRunner,
        parent: QWidget,
        *,
        record: tuple[str, int] | None = None,
        load_access: Callable[[], list[AccessEvent]] | None = None,
        shows_everyone: bool = False,
    ) -> None:
        super().__init__(parent)
        self._services = services
        self._runner = runner
        self._record = record
        self._offset = 0
        self._loading: Task | None = None
        self.setWindowTitle("Historial del registro" if record else "Historial de actividad")
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        add_help_key(self)
        self.resize(SIZE.boundedTo(parent.window().size() - QSize(40, 40)))

        self.tabs = Tabs(self)
        self.tabs.addTab(self._build_activity(), "Actividad")
        if load_access is not None and record is None:
            self.tabs.addTab(self._build_access(shows_everyone), "Accesos")
            self._run(load_access, self.access_table.set_records)
        else:
            self.tabs.tabBar().hide()
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close, self)
        buttons.button(QDialogButtonBox.StandardButton.Close).setText("Cerrar")
        buttons.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        layout.addWidget(self.tabs, 1)
        layout.addWidget(buttons)
        self.table.setFocus()
        self.reload()

    def _build_activity(self) -> QWidget:
        tab = QWidget(self)
        self.type_box = ChoiceBox(TYPE_FILTERS, tab)
        self.action_box = ChoiceBox(ACTION_FILTERS, tab)
        self.name_label = QLabel(tab)
        self.name_label.setWordWrap(True)
        self.name_label.setVisible(self._record is not None)
        filters = QHBoxLayout()
        filters.addWidget(self.name_label, 1)
        for box in (self.type_box, self.action_box):
            box.setVisible(self._record is None)
            box.currentIndexChanged.connect(self._start_again)
            filters.addWidget(box)
        if self._record is None:
            filters.addStretch()
        self.table: RecordTable[ActivityRecord] = RecordTable(
            (
                Column("Cuándo", lambda r: format_moment(r.occurred_at)),
                Column(
                    "Acción",
                    lambda r: ACTION_LABELS[r.action],
                    color=lambda r: Tone.NEGATIVE if r.action in DELETIONS else None,
                ),
                Column("Tipo", lambda r: RECORD_LABELS.get(r.entity_type, r.entity_type)),
                Column("Registro", describe_record),
                Column("Qué cambió", describe_changes),
            ),
            stretch=(3, 4),
            empty_text="No hay actividad con estos filtros.",
            parent=tab,
        )
        self.table.selection_changed.connect(self._show_detail)
        self.detail_label = ToneLabel(Tone.MUTED, parent=tab)
        self.page_label = QLabel(tab)
        self.previous_button = QPushButton("Anterior", tab)
        self.previous_button.clicked.connect(lambda: self._turn_page(-ACTIVITY_PAGE))
        self.next_button = QPushButton("Siguiente", tab)
        self.next_button.clicked.connect(lambda: self._turn_page(ACTIVITY_PAGE))
        pages = QHBoxLayout()
        pages.addWidget(self.page_label, 1)
        for button in (self.previous_button, self.next_button):
            button.setAutoDefault(False)
            button.setEnabled(False)
            pages.addWidget(button)
        layout = QVBoxLayout(tab)
        layout.addLayout(filters)
        layout.addWidget(self.table, 1)
        layout.addWidget(self.detail_label)
        layout.addLayout(pages)
        return tab

    def _build_access(self, shows_everyone: bool) -> QWidget:
        tab = QWidget(self)
        columns = [
            Column("Cuándo", lambda e: format_moment(e.occurred_at)),
            Column("Usuario", lambda e: e.username or "Nombre desconocido"),
            Column(
                "Qué pasó",
                lambda e: ACCESS_LABELS.get(e.event, e.event),
                color=lambda e: Tone.NEGATIVE if e.event.endswith("_FAILED") else None,
            ),
        ]
        if not shows_everyone:
            del columns[1]
        self.access_table: RecordTable[AccessEvent] = RecordTable(
            columns,
            stretch=len(columns) - 1,
            empty_text="Aún no hay accesos registrados.",
            parent=tab,
        )
        note = ToneLabel(
            Tone.MUTED,
            "Si ves un intento que no reconoces, cambia tu contraseña en Archivo.",
            tab,
        )
        layout = QVBoxLayout(tab)
        layout.addWidget(self.access_table, 1)
        layout.addWidget(note)
        return tab

    def criteria(self) -> ActivityFilter:
        if self._record is not None:
            return ActivityFilter((self._record[0],), entity_id=self._record[1])
        return ActivityFilter(self.type_box.value(), self.action_box.value())

    def reload(self) -> None:
        if self._loading is not None:
            self._runner.forget(self._loading)
        criteria, offset, activity = self.criteria(), self._offset, self._services.activity

        def deliver(page: ActivityPage) -> None:
            if task is self._loading:  # A newer search makes this one irrelevant.
                self._show_page(page)

        task = self._loading = self._run(
            lambda: activity.list_page(criteria, offset=offset), deliver
        )

    def _run(self, operation: Callable[[], Any], on_success: Callable[[Any], None]) -> Task:
        return self._runner.run(
            operation, on_success, lambda exc: show_failure(self, exc), owner=self
        )

    def _start_again(self) -> None:
        self._offset = 0
        self.reload()

    def _turn_page(self, step: int) -> None:
        self._offset = max(self._offset + step, 0)
        self.reload()

    def _show_page(self, page: ActivityPage) -> None:
        self.table.set_records(page.records)
        self.table.scrollToTop()
        first, last = page.offset + 1, page.offset + len(page.records)
        self.page_label.setText(f"{first} a {last}, de lo más nuevo a lo más antiguo" * (last > 0))
        self.previous_button.setEnabled(page.offset > 0)
        self.next_button.setEnabled(page.has_more)
        for button in (self.previous_button, self.next_button):
            button.setVisible(page.offset > 0 or page.has_more)
        if self._record is not None and page.records:
            newest = page.records[0]
            kind = RECORD_LABELS.get(newest.entity_type, newest.entity_type)
            self.name_label.setText(f"{kind}: {describe_record(newest)}")
        self._show_detail()

    def _show_detail(self) -> None:
        """Show whole what may not fit in the columns of the chosen row."""
        record = self.table.selected()
        if record is None:
            text = "Elige una fila para leerla completa."
        else:
            changes = describe_changes(record) or "Sin detalle de cambios."
            text = f"{describe_record(record) or ACTION_LABELS[record.action]}\n{changes}"
        self.detail_label.setText(text)
        self.detail_label.setMinimumHeight(self.detail_label.fontMetrics().lineSpacing() * 2)
