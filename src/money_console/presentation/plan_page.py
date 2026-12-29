from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QPalette
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from money_console.application import PlanInput, PlanService
from money_console.application.dto import (
    CushionDTO,
    FixedExpenseDTO,
    PlanPageDTO,
    PlanProgressDTO,
    ProjectionDTO,
)
from money_console.bootstrap import AppContext
from money_console.domain.enums import CurrencyUnit
from money_console.domain.money import Money, MoneyError
from money_console.domain.monthly_plan import FIRST_PROJECTION_DAY
from money_console.domain.period import Period
from money_console.presentation.formatting import (
    CURRENCY_LABELS,
    InputError,
    format_date,
    format_months,
    format_period,
    missing_rates_notice,
)
from money_console.presentation.pages import MonthlyPage
from money_console.presentation.palettes import Tone
from money_console.presentation.stat_tile import StatTile
from money_console.presentation.task_runner import TaskRunner
from money_console.presentation.theme import ToneLabel
from money_console.presentation.widgets import (
    AmountEdit,
    ChoiceBox,
    Column,
    EmptyState,
    FormDialog,
    Note,
    PrimaryButton,
    RecordTable,
    confirm,
)


@dataclass(frozen=True, slots=True)
class PlanRow:
    id: int
    label: str
    amount: Money
    is_result: bool = False


def explain(plan: PlanProgressDTO) -> list[PlanRow]:
    """Write the plan as the subtraction it is."""
    rows = (
        ("Ingresos esperados", plan.expected_income, False),
        ("Ahorro", -plan.savings_target, False),
        ("Gastos fijos", -plan.fixed, False),
        ("Disponible para el resto", plan.available, True),
        ("Otros gastos del mes", -plan.spent, False),
        ("Queda", plan.remaining, True),
    )
    return [PlanRow(number, *row) for number, row in enumerate(rows)]


def describe_today(plan: PlanProgressDTO) -> tuple[Money, str, Tone | None]:
    """Return what can be spent today and how the plan is going."""
    zero = Money(Decimal(0), plan.remaining.unit)
    guide = plan.guide
    if plan.available.is_negative:
        return zero, f"Al plan le faltan {-plan.available}", Tone.NEGATIVE
    if plan.remaining.is_negative:
        return zero, f"Superaste el plan por {-plan.remaining}", Tone.NEGATIVE
    if guide.today.is_negative:
        return zero, f"Hoy te pasaste por {-guide.today}", Tone.WARNING
    until = "Hasta el domingo" if guide.week_end.weekday() == 6 else "Hasta fin de mes"
    return guide.today, f"{until}: {guide.week}", None


class PlanDialog(FormDialog):
    """Writes the plan of a month and says at once what it leaves to spend."""

    help_topic = "plan"

    def __init__(
        self, service: PlanService, runner: TaskRunner, parent: QWidget, page: PlanPageDTO
    ) -> None:
        super().__init__(f"Plan de {format_period(page.period)}", runner, parent)
        self._service = service
        self._page = page
        self.income_edit = AmountEdit(self)
        self.savings_edit = AmountEdit(self)
        self.currency_box = ChoiceBox(CURRENCY_LABELS, self)
        start = page.plan or page.suggestion
        for edit, amount in (
            (self.income_edit, start.expected_income),
            (self.savings_edit, start.savings_target),
        ):
            if amount is not None:
                edit.set_value(amount.amount)
        self.currency_box.set_value(page.currency if page.plan else start.currency)
        self.result_label = Note(parent=self, lines=2)
        self.form.addRow("Ingresos esperados:", self.income_edit)
        self.form.addRow(
            "", Note("Si este mes vivirás de tus ahorros, escribe cuánto piensas usar.", self)
        )
        self.form.addRow("Quiero ahorrar:", self.savings_edit)
        self.form.addRow("Moneda:", self.currency_box)
        self.form.addRow("", self.result_label)
        for signal in (
            self.income_edit.textChanged,
            self.savings_edit.textChanged,
            self.currency_box.currentIndexChanged,
        ):
            signal.connect(self._show_result)
        self._show_result()

    def _show_result(self) -> None:
        fixed = self._page.fixed_total
        text = f"Tus gastos fijos del mes suman {fixed}."
        if self.currency_box.value() is fixed.unit:
            try:
                data = self._read()
                left = Money(data.expected_income - data.savings_target, fixed.unit) - fixed
            except (InputError, MoneyError):
                pass
            else:
                text += f" Quedarían {left} para el resto."
        self.result_label.setText(text)

    def _read(self) -> PlanInput:
        return PlanInput(
            expected_income=self.income_edit.value(),
            savings_target=self.savings_edit.value_or_none() or Decimal(0),
            currency=self.currency_box.value(),
        )

    def build_operation(self) -> Callable[[], Any]:
        data = self._read()
        return lambda: self._service.save(self._page.period, data)


class PlanPage(MonthlyPage):
    title = "Plan del mes"
    help_topic = "plan"
    history_types = ("MonthlyPlan", "KakeiboReview")

    def __init__(self, context: AppContext, runner: TaskRunner, parent: QWidget) -> None:
        super().__init__(context, runner, parent)
        self._view: PlanPageDTO | None = None

        toolbar = QHBoxLayout()
        self.edit_button = PrimaryButton("Crear plan", self)
        self.delete_button = QPushButton("Eliminar", self)
        toolbar.addWidget(self.edit_button)
        toolbar.addWidget(self.delete_button)
        toolbar.addStretch()
        self.page_layout.addLayout(toolbar)

        tiles = QHBoxLayout()
        self.today_tile = StatTile("Puedes gastar hoy", self)
        self.rest_tile = StatTile("Queda para el mes", self)
        self.projection_tile = StatTile("Gasto estimado del mes", self)
        self.cushion_tile = StatTile("Tu colchón", self)
        for tile in (self.today_tile, self.rest_tile, self.projection_tile, self.cushion_tile):
            tiles.addWidget(tile, 1)
        self.page_layout.addLayout(tiles)

        self.table: RecordTable[PlanRow] = RecordTable(
            (
                Column("Cómo se calcula", lambda r: r.label),
                Column(
                    "Monto",
                    lambda r: str(r.amount),
                    numeric=True,
                    color=lambda r: Tone.NEGATIVE if r.is_result and r.amount.is_negative else None,
                ),
            ),
            stretch=0,
            parent=self,
        )
        self.empty_state = EmptyState(
            "Escribe cuánto esperas recibir y cuánto quieres ahorrar. La aplicación descuenta "
            "tus gastos fijos y te dice cuánto puedes gastar cada día.",
            self,
            ("Crear plan", self._edit),
        )
        self.empty_state.text_label.setMinimumWidth(0)
        self.empty_state.text_label.setMaximumWidth(self.empty_state.text_label.width())
        self.fixed_table: RecordTable[FixedExpenseDTO] = RecordTable(
            (
                Column("Gasto fijo", lambda f: f.name),
                Column("Fecha", lambda f: format_date(f.day)),
                Column("Estado", lambda f: "Pagado" if f.is_paid else "Por pagar"),
                Column("Monto", lambda f: str(f.amount), numeric=True),
            ),
            stretch=0,
            is_muted=lambda f: f.is_paid,
            empty_text="Aquí verás los gastos de Recurrentes que tocan en el mes.",
            parent=self,
        )
        columns = QHBoxLayout()
        columns.setSpacing(12)
        columns.addWidget(self.table, 1)
        columns.addWidget(self.empty_state, 1)
        columns.addWidget(self.fixed_table, 1)
        self.page_layout.addLayout(columns, 1)
        self.notice_label = ToneLabel(Tone.WARNING, parent=self)
        self.cushion_note = ToneLabel(Tone.MUTED, parent=self)
        for label in (self.notice_label, self.cushion_note):
            label.hide()
            self.page_layout.addWidget(label)

        self.edit_button.clicked.connect(self._edit)
        self.delete_button.clicked.connect(self._delete)
        self._sync()

    def show_period(self, period: Period) -> None:
        self._view = None
        self._sync()
        super().show_period(period)

    def reload(self) -> None:
        service, period = self.services.plans, self.period
        currency = CurrencyUnit(self._context.settings.general.base_currency)
        self.load(lambda: service.get_period(period, currency), self._show_view)

    def _show_view(self, view: PlanPageDTO) -> None:
        self._view = view
        plan = view.plan
        self.table.set_records(explain(plan) if plan else [])
        self.fixed_table.set_records(view.fixed)
        self._show_plan(plan, is_past=view.period < Period.current())
        self._show_projection(view.projection, plan)
        self._show_cushion(view.cushion)
        self.notice_label.setText(missing_rates_notice(view.missing_rates))
        self.notice_label.setVisible(bool(view.missing_rates))
        self._sync()

    def _show_plan(self, plan: PlanProgressDTO | None, *, is_past: bool) -> None:
        self.today_tile.setVisible(self.period == Period.current())
        self.rest_tile.title_label.setText("Quedó del plan" if is_past else "Queda para el mes")
        if plan is None:
            self.today_tile.show_text("—", "Crea el plan para saberlo")
            self.rest_tile.show_text("—", "Este mes no tiene un plan")
            return
        if plan.guide is not None:
            self.today_tile.show_value(*describe_today(plan))
        self.rest_tile.show_value(
            plan.remaining,
            f"Gastaste {plan.spent} de {plan.available}",
            Tone.NEGATIVE if plan.remaining.is_negative else None,
        )

    def _show_projection(
        self, projection: ProjectionDTO | None, plan: PlanProgressDTO | None
    ) -> None:
        tile = self.projection_tile
        tile.setVisible(projection is not None)
        if projection is None:
            return
        if projection.expense is None:
            tile.show_text("—", f"Se calcula desde el día {FIRST_PROJECTION_DAY}")
        elif plan is not None:
            left = plan.expected_income - projection.expense
            if left.is_negative:
                tile.show_value(projection.expense, f"Te faltarían {-left}", Tone.NEGATIVE)
            else:
                is_enough = left.amount >= plan.savings_target.amount
                tile.show_value(
                    projection.expense,
                    f"Podrías ahorrar {left}",
                    Tone.POSITIVE if is_enough else Tone.WARNING,
                )
        else:
            average = projection.average
            tile.show_value(
                projection.expense,
                "Si sigues a este ritmo" if average is None else f"Tu promedio es {average}",
            )

    def _show_cushion(self, cushion: CushionDTO) -> None:
        tile = self.cushion_tile
        self.cushion_note.setVisible(cushion.total_months is not None)
        if cushion.total_months is None:
            tile.show_text(
                "—",
                "Necesita un mes completo de gastos"
                if not cushion.months
                else "No hay gastos en los últimos meses",
            )
            return
        everything = format_months(cushion.total_months)
        if cushion.essential_months is None:
            tile.show_text(everything, "Con todos tus gastos")
        else:
            tile.show_text(
                format_months(cushion.essential_months),
                f"Solo con lo indispensable. Con todo: {everything}",
            )
        last = (
            "el último mes completo"
            if cushion.months == 1
            else (f"los últimos {cushion.months} meses completos")
        )
        self.cushion_note.setText(
            f"Colchón: tienes {cushion.funds}, descontando lo que debes. En {last} gastaste "
            f"{cushion.monthly_expense} al mes, {cushion.monthly_essential} de ellos en "
            "Supervivencia."
        )

    def _sync(self) -> None:
        view = self._view
        has_plan = view is not None and view.plan is not None
        self.edit_button.setText("Editar plan" if has_plan else "Crear plan")
        self.edit_button.setEnabled(view is not None)
        self.delete_button.setEnabled(has_plan)
        self.empty_state.setVisible(view is not None and not has_plan)
        self.table.setVisible(view is None or has_plan)

    def _edit(self) -> None:
        if self._view is not None:
            dialog = PlanDialog(self.services.plans, self._runner, self, self._view)
            self.open_form(dialog, "Plan guardado")

    def _delete(self) -> None:
        service, period = self.services.plans, self.period
        if confirm(
            self,
            "Eliminar",
            f"¿Eliminar el plan de {format_period(period)}?\n\n"
            "Tus movimientos y tus recurrentes no cambiarán.",
            "Eliminar",
            danger=True,
        ):
            self.run(lambda: service.delete(period), self._finish_delete)

    def _finish_delete(self, _result: object) -> None:
        self.notified.emit("Plan eliminado")
        self.reload()


class PlanButton(QPushButton):
    """What can be spent today, in the home page. It opens the plan.

    Without a plan it is hidden, unless the previous month had one.
    """

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.today_label = QLabel(self)
        self.detail_label = ToneLabel(parent=self)
        self.detail_label.setWordWrap(False)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 5, 12, 5)
        layout.setSpacing(1)
        for label in (self.today_label, self.detail_label):
            # Inside a button, a label takes the color of the button and would ignore its tone.
            label.setForegroundRole(QPalette.ColorRole.WindowText)
            label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
            layout.addWidget(label)

    def sizeHint(self) -> QSize:  # noqa: N802
        return self.layout().sizeHint()

    def minimumSizeHint(self) -> QSize:  # noqa: N802
        return self.sizeHint()

    def show_plan(self, plan: PlanProgressDTO | None, *, lacks_plan: bool) -> None:
        self.setVisible(plan is not None or lacks_plan)
        if plan is None:
            title, detail, tone = "Crear el plan del mes", "Aún no tiene uno", Tone.MUTED
            tip = "Pulsa para decidir cuánto ahorrar este mes."
        else:
            today, detail, tone = describe_today(plan)
            title = f"Puedes gastar hoy: {today}"
            days = plan.guide.days_left
            tip = (
                f"Quedan {plan.remaining} para {days} {'día' if days == 1 else 'días'}. "
                "Pulsa para ver el plan."
            )
        self.today_label.setText(title)
        self.detail_label.setText(detail)
        self.detail_label.set_tone(tone or Tone.MUTED)
        self.setToolTip(tip)
        self.setAccessibleName(f"{title}. {detail}")
        self.updateGeometry()
