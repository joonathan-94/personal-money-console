from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtGui import QResizeEvent
from PySide6.QtWidgets import (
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
from money_console.domain.money import Money
from money_console.presentation.budgets_page import ALERT_LABELS, ALERT_TONES
from money_console.presentation.charts import ChartView, evolution_chart, group_chart
from money_console.presentation.formatting import (
    KAKEIBO_GROUP_LABELS,
    MONTH_NAMES,
    format_percent,
    missing_rates_notice,
)
from money_console.presentation.pages import Page
from money_console.presentation.palettes import Tone
from money_console.presentation.plan_page import PlanButton
from money_console.presentation.recurring_dialogs import ConfirmDateDialog, UpcomingStrip
from money_console.presentation.stat_tile import StatTile
from money_console.presentation.task_runner import TaskRunner
from money_console.presentation.theme import scaled, text_scale
from money_console.presentation.widgets import Card, Column, EmptyState, PrimaryButton, RecordTable

THREE_COLUMNS_WIDTH = 860  # With texts of the normal size.
ROW_HEIGHT = 150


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
        self.plan_button = PlanButton(self)
        self.plan_button.hide()
        self.plan_button.clicked.connect(lambda: self.section_requested.emit("Plan del mes"))
        actions.addWidget(self.plan_button)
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
                # The columns are narrow, so the word «Grupo» would leave nothing else to read.
                Column(
                    "Presupuesto",
                    lambda b: b.category_name or KAKEIBO_GROUP_LABELS[b.kakeibo_group],
                ),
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
        self.chart_card = Card("Últimos meses", self.chart, self)

        self._grid = QGridLayout()
        self._grid.setSpacing(12)
        self._cards = (
            self.accounts_table,
            self.chart_card,
            group_card,
            self.goals_table,
            self.budgets_table,
            self.categories_table,
        )
        self._columns = 0
        self._arrange()
        content_layout.addLayout(self._grid, 1)

    def resizeEvent(self, event: QResizeEvent) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._arrange()

    def _arrange(self) -> None:
        """Use two columns when large texts leave no room for three; the section then scrolls."""
        # The section may be wider than what is seen of it, precisely because of its columns.
        seen = self.visibleRegion().boundingRect().width() or self.width()
        columns = 3 if text_scale() == 1 or seen >= scaled(THREE_COLUMNS_WIDTH) else 2
        if columns == self._columns:
            return
        self._columns = columns
        for number, card in enumerate(self._cards):
            self._grid.addWidget(card, number // columns, number % columns)
        for column, stretch in enumerate((6, 7, 6) if columns == 3 else (1, 1, 0)):
            self._grid.setColumnStretch(column, stretch)
        for row, stretch in enumerate((3, 2, 0) if columns == 3 else (1, 1, 1)):
            self._grid.setRowStretch(row, stretch)
            self._grid.setRowMinimumHeight(row, 0 if columns == 3 else scaled(ROW_HEIGHT))

    def reload(self) -> None:
        self._arrange()
        services, settings = self.services, self._context.settings
        currency = CurrencyUnit(settings.general.base_currency)
        threshold = settings.budgets.alert_threshold_percent

        self.load(
            lambda: services.dashboard.get(currency, alert_threshold=threshold), self._show_view
        )

    def _confirm_date(self, entry: UpcomingDTO) -> None:
        if entry.card_id is not None:
            self.pay_card(entry.card_id, entry.amount)
            return
        dialog = ConfirmDateDialog(
            self.services.recurring, self._runner, self, entry, self._context.settings
        )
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
        self.plan_button.show_plan(view.plan, lacks_plan=view.lacks_plan)
        self.upcoming_strip.show_entries(view.upcoming)
        self.accounts_table.set_records(overview.accounts)
        self.budgets_table.set_records(view.budgets)
        self.goals_table.set_records(view.goals)
        self.chart_card.title_label.setText(
            f"Últimos {len(overview.months)} meses, en {overview.total.unit.value}"
        )
        self.chart.set_chart(evolution_chart(overview.months))
        spent = any(not group.amount.is_zero for group in insights.groups)
        self.group_chart.set_chart(group_chart(insights.groups) if spent else None)
        self.categories_table.set_records(insights.categories)
