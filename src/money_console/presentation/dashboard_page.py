from __future__ import annotations

from decimal import Decimal

from PySide6.QtCore import QEasingCurve, QVariantAnimation, Signal
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from money_console.application.dto import (
    AccountDTO,
    BudgetDTO,
    CategoryTotalDTO,
    DashboardDTO,
    GoalDTO,
    UpcomingDTO,
)
from money_console.bootstrap import AppContext
from money_console.domain.enums import CurrencyUnit
from money_console.domain.money import Money, round_to_unit
from money_console.presentation.budgets_page import ALERT_LABELS, ALERT_TONES, budget_name
from money_console.presentation.charts import ChartView, evolution_chart, group_chart
from money_console.presentation.formatting import MONTH_NAMES, format_percent, missing_rates_notice
from money_console.presentation.motion import motion
from money_console.presentation.pages import Page
from money_console.presentation.recurring_dialogs import ConfirmDateDialog, UpcomingStrip
from money_console.presentation.task_runner import TaskRunner
from money_console.presentation.theme import Tone, ToneLabel
from money_console.presentation.widgets import Card, Column, EmptyState, PrimaryButton, RecordTable

COUNT_MS = 600


class StatTile(QFrame):
    """One figure of the month. A new amount counts up from the previous one."""

    def __init__(self, title: str, parent: QWidget) -> None:
        super().__init__(parent)
        self.setFrameShape(QFrame.Shape.StyledPanel)
        layout = QVBoxLayout(self)
        layout.setSpacing(2)
        self.title_label = QLabel(title, self)
        self.value_label = QLabel("—", self)
        font = QFont()  # The family stays inherited, so it follows the theme.
        font.setPointSizeF(font.pointSizeF() * 1.7)
        font.setWeight(QFont.Weight.DemiBold)
        self.value_label.setFont(font)
        self.detail_label = ToneLabel(parent=self)
        for label in (self.title_label, self.value_label, self.detail_label):
            layout.addWidget(label)
        layout.addStretch()
        self._amount: Money | None = None
        self._start = Decimal(0)
        self._counter = QVariantAnimation(self)
        self._counter.setStartValue(0.0)
        self._counter.setEndValue(1.0)
        self._counter.setDuration(COUNT_MS)
        self._counter.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._counter.valueChanged.connect(self._count)

    def show_value(self, amount: Money, detail: str, tone: Tone | None = None) -> None:
        previous = self._amount
        self._amount = amount
        self.detail_label.setText(detail)
        self.detail_label.set_tone(tone)
        self.setAccessibleName(f"{self.title_label.text()}: {amount}")
        self._counter.stop()
        if amount == previous or not motion().enabled or not self.isVisible():
            self.value_label.setText(str(amount))
            return
        same_unit = previous is not None and previous.unit is amount.unit
        self._start = previous.amount if same_unit else Decimal(0)
        self._counter.start()

    def _count(self, progress: float) -> None:
        amount = self._amount
        value = self._start + (amount.amount - self._start) * Decimal(str(progress))
        self.value_label.setText(str(Money(round_to_unit(value, amount.unit), amount.unit)))


def _change(current: Money, previous: Money, month: str, *, more_is_good: bool) -> tuple:
    """Compare with the same days of the previous month, as text and as meaning."""
    if previous.is_zero:
        return f"Sin datos de {month} a esta fecha", None
    percent = (current.amount - previous.amount) * 100 / abs(previous.amount)
    if abs(percent) < 1:
        return f"Igual que en {month} a esta fecha", None
    arrow = "▲" if percent > 0 else "▼"
    tone = Tone.POSITIVE if (percent > 0) is more_is_good else Tone.NEGATIVE
    return f"{arrow} {format_percent(abs(percent))} frente a {month} a esta fecha", tone


class DashboardPage(Page):
    title = "Inicio"
    help_topic = "inicio"
    start_requested = Signal()
    restore_requested = Signal()

    def __init__(self, context: AppContext, runner: TaskRunner, parent: QWidget) -> None:
        super().__init__(context, runner, parent)
        self.welcome = EmptyState(
            "Aquí verás cuánto tienes, en qué gastas y cómo avanza tu ahorro. Para empezar "
            "solo hace falta elegir tu moneda y agregar la primera cuenta.",
            self,
            ("Empezar", self.start_requested.emit),
            ("Restaurar un respaldo…", self.restore_requested.emit),
            title="Te damos la bienvenida",
        )
        self.welcome.hide()
        self.page_layout.addWidget(self.welcome, 1)
        self.content = QWidget(self)
        content_layout = QVBoxLayout(self.content)
        content_layout.setContentsMargins(0, 0, 0, 0)
        content_layout.setSpacing(12)
        self.page_layout.addWidget(self.content, 1)

        actions = QHBoxLayout()
        self.expense_button = PrimaryButton("Registrar gasto", self)
        self.income_button = QPushButton("Registrar ingreso", self)
        self.transfer_button = QPushButton("Transferir", self)
        self.review_button = QPushButton("Revisión Kakeibo", self)
        for button in (
            self.expense_button,
            self.income_button,
            self.transfer_button,
            self.review_button,
        ):
            actions.addWidget(button)
        actions.addStretch()
        content_layout.addLayout(actions)

        tiles = QHBoxLayout()
        self.total_tile = StatTile("Saldo total", self)
        self.income_tile = StatTile("Ingresos del mes", self)
        self.expense_tile = StatTile("Gastos del mes", self)
        self.net_tile = StatTile("Ahorro del mes", self)
        for tile in (self.total_tile, self.income_tile, self.expense_tile, self.net_tile):
            tiles.addWidget(tile, 1)
        content_layout.addLayout(tiles)

        self.upcoming_strip = UpcomingStrip(self)
        self.upcoming_strip.hide()
        self.upcoming_strip.chosen.connect(self._confirm_date)
        self.upcoming_strip.all_button.clicked.connect(
            lambda: self.section_requested.emit("Recurrentes")
        )
        content_layout.addWidget(self.upcoming_strip)

        self.notice_label = QLabel(self)
        self.notice_label.setWordWrap(True)
        self.notice_label.hide()
        content_layout.addWidget(self.notice_label)

        self.accounts_table: RecordTable[AccountDTO] = RecordTable(
            (
                Column("Cuenta", lambda a: a.name),
                Column(
                    "Saldo",
                    lambda a: str(a.balance),
                    numeric=True,
                    color=lambda a: Tone.NEGATIVE if a.balance.is_negative else None,
                ),
            ),
            stretch=0,
            is_muted=lambda account: not account.is_active,
            parent=self,
        )
        self.budgets_table: RecordTable[BudgetDTO] = RecordTable(
            (
                Column("Presupuesto", budget_name),
                Column("Disponible", lambda b: str(b.remaining), numeric=True),
                Column(
                    "Estado",
                    lambda b: ALERT_LABELS[b.alert],
                    color=lambda b: ALERT_TONES.get(b.alert),
                ),
            ),
            stretch=0,
            empty_text="Pon un límite a tus gastos en Presupuestos.",
            parent=self,
        )
        self.goals_table: RecordTable[GoalDTO] = RecordTable(
            (
                Column("Meta", lambda g: g.name),
                Column("Falta", lambda g: str(g.remaining), numeric=True),
                Column(
                    "Avance",
                    lambda g: format_percent(g.percent),
                    numeric=True,
                    percent=lambda g: g.percent,
                ),
            ),
            stretch=0,
            empty_text="Ahorra para algo concreto en Metas.",
            parent=self,
        )
        self.categories_table: RecordTable[CategoryTotalDTO] = RecordTable(
            (
                Column("Categoría", lambda c: c.name),
                Column("Gasto", lambda c: str(c.amount), numeric=True),
                Column(
                    "Parte",
                    lambda c: format_percent(c.percent),
                    numeric=True,
                    percent=lambda c: c.percent,
                ),
            ),
            stretch=0,
            empty_text="Aquí verás en qué se va más dinero.",
            parent=self,
        )
        self.group_chart = ChartView("Aún no hay gastos este mes.", self)
        group_card = Card("Gasto del mes por grupo Kakeibo", self.group_chart, self)
        self.chart = ChartView("Aquí verás la evolución cuando registres ingresos o gastos.", self)
        self.chart_card = Card("Ingresos y gastos de los últimos meses", self.chart, self)

        grid = QGridLayout()
        grid.setSpacing(12)
        grid.addWidget(self.accounts_table, 0, 0)
        grid.addWidget(self.chart_card, 0, 1)
        grid.addWidget(group_card, 0, 2)
        grid.addWidget(self.goals_table, 1, 0)
        grid.addWidget(self.budgets_table, 1, 1)
        grid.addWidget(self.categories_table, 1, 2)
        grid.setColumnStretch(0, 6)
        grid.setColumnStretch(1, 7)
        grid.setColumnStretch(2, 6)
        grid.setRowStretch(0, 3)
        grid.setRowStretch(1, 2)
        content_layout.addLayout(grid, 1)

    def reload(self) -> None:
        services, settings = self.services, self._context.settings
        currency = CurrencyUnit(settings.general.base_currency)
        threshold = settings.budgets.alert_threshold_percent

        self.load(
            lambda: services.dashboard.get(currency, alert_threshold=threshold), self._show_view
        )

    def _confirm_date(self, entry: UpcomingDTO) -> None:
        dialog = ConfirmDateDialog(self.services.recurring, self._runner, self, entry)
        self.open_form(dialog, dialog.done_text)

    def _show_view(self, view: DashboardDTO) -> None:
        overview, insights = view.overview, view.insights
        self.welcome.setVisible(not overview.accounts)
        self.help_topic = "inicio" if overview.accounts else "primeros-pasos"
        self.content.setVisible(bool(overview.accounts))
        current = overview.months[-1]
        before = MONTH_NAMES[overview.months[-2].period.month - 1]
        self.total_tile.show_value(
            overview.total,
            f"Tienes {overview.assets} · Debes {-overview.debts}"
            if overview.debts.is_negative
            else "Suma de tus cuentas",
        )
        self.income_tile.show_value(
            current.income,
            *_change(current.income, insights.previous_income, before, more_is_good=True),
        )
        detail, tone = _change(
            current.expense, insights.previous_expense, before, more_is_good=False
        )
        self.expense_tile.show_value(
            current.expense, f"{detail}\n{insights.daily_expense} por día", tone
        )
        rate = insights.savings_rate
        self.net_tile.show_value(
            current.net,
            "Sin ingresos este mes" if rate is None else f"Tasa de ahorro: {format_percent(rate)}",
            None if rate is None else Tone.NEGATIVE if rate < 0 else Tone.POSITIVE,
        )
        self.notice_label.setText(missing_rates_notice(overview.missing_rates))
        self.notice_label.setVisible(bool(overview.missing_rates))
        self.upcoming_strip.show_entries(view.upcoming)
        self.accounts_table.set_records(overview.accounts)
        self.budgets_table.set_records(view.budgets)
        self.goals_table.set_records(view.goals)
        self.chart_card.title_label.setText(
            f"Ingresos y gastos de los últimos {len(overview.months)} meses, "
            f"en {overview.total.unit.value}"
        )
        self.chart.set_chart(evolution_chart(overview.months))
        spent = any(not group.amount.is_zero for group in insights.groups)
        self.group_chart.set_chart(group_chart(insights.groups) if spent else None)
        self.categories_table.set_records(insights.categories)
