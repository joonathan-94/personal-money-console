from __future__ import annotations

from dataclasses import dataclass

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

from money_console.application.dto import AccountDTO, BudgetDTO, GoalDTO, OverviewDTO
from money_console.bootstrap import AppContext
from money_console.domain.enums import CurrencyUnit
from money_console.domain.period import Period
from money_console.presentation.budgets_page import ALERT_LABELS, ALERT_TONES, budget_name
from money_console.presentation.charts import ChartView, evolution_chart
from money_console.presentation.formatting import MONTH_NAMES, format_percent, missing_rates_notice
from money_console.presentation.pages import Page
from money_console.presentation.task_runner import TaskRunner
from money_console.presentation.theme import Tone
from money_console.presentation.widgets import Column, RecordTable


@dataclass(frozen=True, slots=True)
class _DashboardView:
    overview: OverviewDTO
    budgets: tuple[BudgetDTO, ...]
    goals: tuple[GoalDTO, ...]


class StatTile(QFrame):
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
        self.detail_label = QLabel(self)
        for label in (self.title_label, self.value_label, self.detail_label):
            layout.addWidget(label)

    def show_value(self, value: object, detail: str) -> None:
        self.value_label.setText(str(value))
        self.detail_label.setText(detail)


class DashboardPage(Page):
    title = "Inicio"

    def __init__(self, context: AppContext, runner: TaskRunner, parent: QWidget) -> None:
        super().__init__(context, runner, parent)
        actions = QHBoxLayout()
        self.expense_button = QPushButton("Registrar gasto", self)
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
        self.page_layout.addLayout(actions)

        tiles = QHBoxLayout()
        self.total_tile = StatTile("Saldo total", self)
        self.income_tile = StatTile("Ingresos del mes", self)
        self.expense_tile = StatTile("Gastos del mes", self)
        self.net_tile = StatTile("Ingresos menos gastos", self)
        for tile in (self.total_tile, self.income_tile, self.expense_tile, self.net_tile):
            tiles.addWidget(tile, 1)
        self.page_layout.addLayout(tiles)

        self.notice_label = QLabel(self)
        self.notice_label.setWordWrap(True)
        self.notice_label.hide()
        self.page_layout.addWidget(self.notice_label)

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
                Column("Presupuesto del mes", budget_name),
                Column("Disponible", lambda b: str(b.remaining), numeric=True),
                Column("Uso", lambda b: format_percent(b.percent), numeric=True),
                Column(
                    "Estado",
                    lambda b: ALERT_LABELS[b.alert],
                    color=lambda b: ALERT_TONES.get(b.alert),
                ),
            ),
            stretch=0,
            parent=self,
        )
        self.goals_table: RecordTable[GoalDTO] = RecordTable(
            (
                Column("Meta", lambda g: g.name),
                Column("Falta", lambda g: str(g.remaining), numeric=True),
                Column("Avance", lambda g: format_percent(g.percent), numeric=True),
            ),
            stretch=0,
            parent=self,
        )
        self.chart_title = QLabel("Ingresos y gastos de los últimos meses", self)
        self.chart = ChartView("Aquí verás la evolución cuando registres ingresos o gastos.", self)
        chart_box = QVBoxLayout()
        chart_box.addWidget(self.chart_title)
        chart_box.addWidget(self.chart, 1)

        grid = QGridLayout()
        grid.setSpacing(12)
        grid.addWidget(self.accounts_table, 0, 0)
        grid.addLayout(chart_box, 0, 1)
        grid.addWidget(self.goals_table, 1, 0)
        grid.addWidget(self.budgets_table, 1, 1)
        grid.setColumnStretch(0, 2)
        grid.setColumnStretch(1, 3)
        grid.setRowStretch(0, 3)
        grid.setRowStretch(1, 2)
        self.page_layout.addLayout(grid, 1)

    def reload(self) -> None:
        services, settings = self.services, self._context.settings
        currency = CurrencyUnit(settings.general.base_currency)
        threshold = settings.budgets.alert_threshold_percent

        def query() -> _DashboardView:
            return _DashboardView(
                overview=services.reports.get_overview(currency),
                budgets=services.budgets.get_period(
                    Period.current(), alert_threshold=threshold
                ).budgets,
                goals=services.goals.list_all(),
            )

        self.load(query, self._show_view)

    def _show_view(self, view: _DashboardView) -> None:
        overview = view.overview
        previous, current = overview.months[-2:]
        before = MONTH_NAMES[previous.period.month - 1].capitalize()
        self.total_tile.show_value(
            overview.total,
            f"Tienes {overview.assets} · Debes {-overview.debts}"
            if overview.debts.is_negative
            else "Suma de tus cuentas",
        )
        self.income_tile.show_value(current.income, f"{before}: {previous.income}")
        self.expense_tile.show_value(current.expense, f"{before}: {previous.expense}")
        self.net_tile.show_value(current.net, f"{before}: {previous.net}")
        self.notice_label.setText(missing_rates_notice(overview.missing_rates))
        self.notice_label.setVisible(bool(overview.missing_rates))
        self.accounts_table.set_records(overview.accounts)
        self.budgets_table.set_records(view.budgets)
        self.goals_table.set_records(view.goals)
        self.chart_title.setText(
            f"Ingresos y gastos de los últimos {len(overview.months)} meses, "
            f"en {overview.total.unit.value}"
        )
        self.chart.set_chart(evolution_chart(overview.months))
