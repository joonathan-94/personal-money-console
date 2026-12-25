from __future__ import annotations

from collections import Counter
from collections.abc import Callable
from typing import Any

from PySide6.QtGui import QColor
from PySide6.QtWidgets import QHBoxLayout, QLabel, QMessageBox, QPushButton, QWidget

from money_console.application import BudgetInput, BudgetService
from money_console.application.dto import BudgetDTO, BudgetPeriodDTO, CategoryDTO
from money_console.bootstrap import AppContext
from money_console.domain.enums import BudgetAlert, CurrencyUnit, KakeiboGroup
from money_console.domain.period import Period
from money_console.presentation.formatting import (
    CURRENCY_LABELS,
    KAKEIBO_GROUP_LABELS,
    format_percent,
    format_period,
)
from money_console.presentation.pages import Page
from money_console.presentation.task_runner import TaskRunner
from money_console.presentation.widgets import (
    NEGATIVE_COLOR,
    WARNING_COLOR,
    AmountEdit,
    ChoiceBox,
    Column,
    FormDialog,
    RecordTable,
    confirm,
)

ALERT_LABELS = {
    BudgetAlert.NONE: "Dentro del límite",
    BudgetAlert.NEAR_LIMIT: "Cerca del límite",
    BudgetAlert.EXCEEDED: "Superado",
}
ALERT_COLORS = {
    BudgetAlert.NEAR_LIMIT: WARNING_COLOR,
    BudgetAlert.EXCEEDED: NEGATIVE_COLOR,
}

Scope = KakeiboGroup | int


def budget_name(budget: BudgetDTO) -> str:
    if budget.kakeibo_group is not None:
        return f"Grupo {KAKEIBO_GROUP_LABELS[budget.kakeibo_group]}"
    return budget.category_name or ""


def _alert_color(budget: BudgetDTO) -> QColor | None:
    return ALERT_COLORS.get(budget.alert)


class BudgetDialog(FormDialog):
    """Creates a budget or changes its amount; the scope of an existing one is fixed."""

    def __init__(
        self,
        service: BudgetService,
        runner: TaskRunner,
        parent: QWidget,
        period: Period,
        scopes: dict[Scope, str],
        budget: BudgetDTO | None = None,
        *,
        default_currency: CurrencyUnit = CurrencyUnit.CLP,
    ) -> None:
        super().__init__("Editar presupuesto" if budget else "Nuevo presupuesto", runner, parent)
        self._service = service
        self._period = period
        self._budget = budget
        self.scope_box = ChoiceBox(scopes, self)
        self.amount_edit = AmountEdit(self)
        self.currency_box = ChoiceBox(CURRENCY_LABELS, self)
        self.currency_box.set_value(default_currency)

        self.form.addRow("Mes:", QLabel(format_period(period), self))
        if budget is None:
            self.form.addRow("Para:", self.scope_box)
        else:
            self.scope_box.hide()
            self.form.addRow("Para:", QLabel(budget_name(budget), self))
            self.amount_edit.set_value(budget.planned.amount)
            self.currency_box.set_value(budget.planned.unit)
        self.form.addRow("Monto planificado:", self.amount_edit)
        self.form.addRow("Moneda:", self.currency_box)

    def build_operation(self) -> Callable[[], Any]:
        amount, currency = self.amount_edit.value(), self.currency_box.value()
        if self._budget is not None:
            budget_id = self._budget.id
            return lambda: self._service.update(budget_id, amount, currency)
        scope = self.scope_box.value()
        is_group = isinstance(scope, KakeiboGroup)
        data = BudgetInput(
            period=self._period,
            amount=amount,
            currency=currency,
            kakeibo_group=scope if is_group else None,
            category_id=None if is_group else scope,
        )
        return lambda: self._service.create(data)


class BudgetsPage(Page):
    title = "Presupuestos"

    def __init__(self, context: AppContext, runner: TaskRunner, parent: QWidget) -> None:
        super().__init__(context, runner, parent)
        self.period = Period.current()
        self._view: BudgetPeriodDTO | None = None

        navigation = QHBoxLayout()
        self.previous_button = QPushButton("Mes anterior", self)
        self.period_label = QLabel(self)
        self.next_button = QPushButton("Mes siguiente", self)
        self.current_button = QPushButton("Mes actual", self)
        for widget in (
            self.previous_button,
            self.period_label,
            self.next_button,
            self.current_button,
        ):
            navigation.addWidget(widget)
        navigation.addStretch()
        self.page_layout.addLayout(navigation)

        toolbar = QHBoxLayout()
        self.new_button = QPushButton("Nuevo presupuesto", self)
        self.edit_button = QPushButton("Editar", self)
        self.delete_button = QPushButton("Eliminar", self)
        self.close_button = QPushButton("Cerrar mes", self)
        for button in (self.new_button, self.edit_button, self.delete_button):
            toolbar.addWidget(button)
        toolbar.addStretch()
        toolbar.addWidget(self.close_button)
        self.page_layout.addLayout(toolbar)

        self.summary_label = QLabel(self)
        self.summary_label.setWordWrap(True)
        self.page_layout.addWidget(self.summary_label)
        self.table: RecordTable[BudgetDTO] = RecordTable(
            (
                Column("Presupuesto", budget_name),
                Column("Planificado", lambda b: str(b.planned), numeric=True),
                Column("Gastado", lambda b: str(b.actual), numeric=True),
                Column(
                    "Disponible",
                    lambda b: str(b.remaining),
                    numeric=True,
                    color=lambda b: NEGATIVE_COLOR if b.remaining.is_negative else None,
                ),
                Column("Uso", lambda b: format_percent(b.percent), numeric=True),
                Column("Estado", lambda b: ALERT_LABELS[b.alert], color=_alert_color),
            ),
            stretch=0,
            parent=self,
        )
        self.page_layout.addWidget(self.table)

        self.previous_button.clicked.connect(lambda: self.show_period(self.period.shift(-1)))
        self.next_button.clicked.connect(lambda: self.show_period(self.period.shift(1)))
        self.current_button.clicked.connect(lambda: self.show_period(Period.current()))
        self.new_button.clicked.connect(self._create)
        self.edit_button.clicked.connect(self._edit_selected)
        self.delete_button.clicked.connect(self._delete_selected)
        self.close_button.clicked.connect(self._toggle_closed)
        self.table.doubleClicked.connect(self._edit_selected)
        self.table.selection_changed.connect(self._sync_buttons)
        self.period_label.setText(format_period(self.period))
        self._sync_buttons()

    def show_period(self, period: Period) -> None:
        self.period = period
        self._view = None
        self.period_label.setText(format_period(period))
        self._sync_buttons()
        self.reload()

    def reload(self) -> None:
        service, period = self.services.budgets, self.period
        threshold = self._context.settings.budgets.alert_threshold_percent
        self.load(lambda: service.get_period(period, alert_threshold=threshold), self._show_view)

    def _show_view(self, view: BudgetPeriodDTO) -> None:
        self._view = view
        self.table.set_records(view.budgets)
        self.summary_label.setText(self._summarize(view))
        self._sync_buttons()

    @staticmethod
    def _summarize(view: BudgetPeriodDTO) -> str:
        if not view.budgets:
            return (
                "No hay presupuestos este mes. Crea uno para un grupo Kakeibo o una categoría "
                "y compáralo con tus gastos."
            )
        alerts = Counter(budget.alert for budget in view.budgets)
        parts = [
            f"{ALERT_LABELS[alert]}: {alerts[alert]}"
            for alert in (BudgetAlert.EXCEEDED, BudgetAlert.NEAR_LIMIT, BudgetAlert.NONE)
            if alerts[alert]
        ]
        lines = [" · ".join(parts)]
        if view.is_closed:
            lines.append("Mes cerrado: conserva el gasto que había al cerrarlo.")
        units = sorted({m.unit.value for budget in view.budgets for m in budget.unconverted})
        if units:
            lines.append(
                f"Faltan gastos en {' y '.join(units)} porque no hay una tasa para su fecha. "
                "Regístrala en la sección Tasas."
            )
        return "\n".join(lines)

    def _sync_buttons(self) -> None:
        view, selected = self._view, self.table.selected()
        is_open = view is not None and not view.is_closed
        self.new_button.setEnabled(is_open)
        self.edit_button.setEnabled(is_open and selected is not None)
        self.delete_button.setEnabled(is_open and selected is not None)
        is_closed = view is not None and view.is_closed
        self.close_button.setText("Reabrir mes" if is_closed else "Cerrar mes")
        self.close_button.setEnabled(
            is_closed or (view is not None and view.has_ended and bool(view.budgets))
        )
        self.close_button.setToolTip(
            "" if view is None or view.has_ended else "Podrás cerrarlo cuando termine el mes"
        )

    def _create(self) -> None:
        service = self.services.categories
        self.run(lambda: service.list_all(active_only=True), self._open_new_form)

    def _open_new_form(self, categories: tuple[CategoryDTO, ...]) -> None:
        budgets = self.table.records
        used: set[Scope | None] = {b.kakeibo_group for b in budgets}
        used |= {b.category_id for b in budgets}
        scopes: dict[Scope, str] = {
            group: f"Grupo {label}"
            for group, label in KAKEIBO_GROUP_LABELS.items()
            if group not in used
        }
        scopes |= {
            category.id: f"{category.name} · {KAKEIBO_GROUP_LABELS[category.kakeibo_group]}"
            for category in categories
            if category.id not in used
        }
        if not scopes:
            QMessageBox.information(
                self,
                "Presupuestos completos",
                "Todos los grupos y categorías ya tienen presupuesto este mes.",
            )
            return
        self._show_form(scopes, None)

    def _edit_selected(self) -> None:
        budget = self.table.selected()
        if budget is not None and self.edit_button.isEnabled():
            self._show_form({}, budget)

    def _show_form(self, scopes: dict[Scope, str], budget: BudgetDTO | None) -> None:
        dialog = BudgetDialog(
            self.services.budgets,
            self._runner,
            self,
            self.period,
            scopes,
            budget,
            default_currency=CurrencyUnit(self._context.settings.general.base_currency),
        )
        self.open_form(dialog, "Presupuesto guardado")

    def _delete_selected(self) -> None:
        budget = self.table.selected()
        if budget is None or not confirm(
            self,
            "Eliminar",
            f"¿Eliminar el presupuesto «{budget_name(budget)}» de {format_period(self.period)}?\n\n"
            "Tus gastos no cambiarán, pero el presupuesto no se podrá recuperar.",
            "Eliminar",
        ):
            return
        service = self.services.budgets
        self.run(
            lambda: service.delete(budget.id), lambda _result: self._finish("Presupuesto eliminado")
        )

    def _toggle_closed(self) -> None:
        if self._view is None:
            return
        service, period, month = self.services.budgets, self.period, format_period(self.period)
        if self._view.is_closed:
            accept, action, message = "Reabrir", service.reopen_period, "Mes reabierto"
            question = (
                f"¿Reabrir {month}?\n\nEl gasto guardado al cerrar se descartará y se volverá "
                "a calcular con los movimientos actuales."
            )
        else:
            accept, action, message = "Cerrar mes", service.close_period, "Mes cerrado"
            question = (
                f"¿Cerrar {month}?\n\nSus presupuestos conservarán el gasto actual, aunque "
                "después cambies movimientos, categorías o tasas."
            )
        if confirm(self, accept, question, accept):
            self.run(lambda: action(period), lambda _result: self._finish(message))

    def _finish(self, message: str) -> None:
        self.notified.emit(message)
        self.reload()
