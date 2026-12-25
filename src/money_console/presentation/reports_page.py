from __future__ import annotations

from collections.abc import Callable, Mapping
from datetime import date
from pathlib import Path

from PySide6.QtCore import QStandardPaths
from PySide6.QtWidgets import (
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from money_console.application.dto import (
    CategoryTotalDTO,
    GoalTotalDTO,
    MonthTotalDTO,
    ReportDTO,
)
from money_console.application.ports import ReportFilter
from money_console.bootstrap import AppContext, apply_settings
from money_console.config.settings import AppSettings, save_preferences
from money_console.domain.enums import CurrencyUnit
from money_console.domain.period import Period, business_today
from money_console.infrastructure.files import write_text_file
from money_console.presentation.charts import (
    Chart,
    ChartView,
    evolution_chart,
    goals_chart,
    group_chart,
)
from money_console.presentation.formatting import (
    KAKEIBO_GROUP_LABELS,
    format_date,
    format_decimal,
    format_percent,
    format_period,
)
from money_console.presentation.movement_dialog import MovementLookups
from money_console.presentation.pages import Page
from money_console.presentation.report_export import EXPORT_FORMATS, ExportFormat
from money_console.presentation.task_runner import TaskRunner
from money_console.presentation.widgets import (
    NEGATIVE_COLOR,
    ChoiceBox,
    Column,
    DateEdit,
    RecordTable,
    confirm,
)

CUSTOM_RANGE = "custom"
RANGES: Mapping[str, str] = {
    "1": "Este mes",
    "previous": "Mes anterior",
    "3": "Últimos 3 meses",
    "6": "Últimos 6 meses",
    "12": "Últimos 12 meses",
    "year": "Este año",
    CUSTOM_RANGE: "Elegir fechas",
}


def range_dates(name: str, today: date) -> tuple[date, date]:
    current = Period(today.year, today.month)
    if name == "previous":
        return current.shift(-1).start, current.shift(-1).end
    if name == "year":
        return date(today.year, 1, 1), date(today.year, 12, 31)
    return current.shift(1 - int(name)).start, current.end


class ReportsPage(Page):
    title = "Reportes"

    def __init__(self, context: AppContext, runner: TaskRunner, parent: QWidget) -> None:
        super().__init__(context, runner, parent)
        self._report: ReportDTO | None = None
        self._build_filters()
        self.summary_label = QLabel(self)
        self.summary_label.setWordWrap(True)
        self.page_layout.addWidget(self.summary_label)

        self.months_table: RecordTable[MonthTotalDTO] = RecordTable(
            (
                Column("Mes", lambda m: format_period(m.period)),
                Column("Ingresos", lambda m: str(m.income), numeric=True),
                Column("Gastos", lambda m: str(m.expense), numeric=True),
                Column(
                    "Diferencia",
                    lambda m: str(m.net),
                    numeric=True,
                    color=lambda m: NEGATIVE_COLOR if m.net.is_negative else None,
                ),
            ),
            stretch=0,
            parent=self,
        )
        self.categories_table: RecordTable[CategoryTotalDTO] = RecordTable(
            (
                Column("Categoría", lambda c: c.name),
                Column("Grupo Kakeibo", lambda c: KAKEIBO_GROUP_LABELS[c.kakeibo_group]),
                Column("Gastos", lambda c: str(c.amount), numeric=True),
                Column("Del total", lambda c: format_percent(c.percent), numeric=True),
            ),
            stretch=0,
            parent=self,
        )
        self.goals_table: RecordTable[GoalTotalDTO] = RecordTable(
            (
                Column("Meta", lambda g: g.name),
                Column("Objetivo", lambda g: str(g.target), numeric=True),
                Column("Ahorrado", lambda g: str(g.saved), numeric=True),
                Column("Avance", lambda g: format_percent(g.percent), numeric=True),
            ),
            stretch=0,
            parent=self,
        )
        self.evolution_view = ChartView(runner, "No hay ingresos ni gastos en estas fechas.", self)
        self.groups_view = ChartView(runner, "No hay gastos en estas fechas.", self)
        self.goals_view = ChartView(runner, "No hay metas para este reporte.", self)
        self.tabs = QTabWidget(self)
        for title, chart, table in (
            ("Evolución", self.evolution_view, self.months_table),
            ("Grupos y categorías", self.groups_view, self.categories_table),
            ("Metas", self.goals_view, self.goals_table),
        ):
            tab = QWidget(self.tabs)
            layout = QVBoxLayout(tab)
            layout.addWidget(chart, 1)
            layout.addWidget(table, 1)
            self.tabs.addTab(tab, title)
        self.page_layout.addWidget(self.tabs, 1)

    def _build_filters(self) -> None:
        dates = QHBoxLayout()
        self.range_box = ChoiceBox(RANGES, self)
        self.range_box.set_value("6")
        start, end = range_dates("6", business_today())
        self.from_edit = DateEdit(start, self)
        self.to_edit = DateEdit(end, self)
        self.export_button = QPushButton("Exportar…", self)
        self.export_button.setEnabled(False)
        dates.addWidget(self.range_box)
        dates.addWidget(QLabel("Desde", self))
        dates.addWidget(self.from_edit)
        dates.addWidget(QLabel("Hasta", self))
        dates.addWidget(self.to_edit)
        dates.addStretch()
        dates.addWidget(self.export_button)
        self.page_layout.addLayout(dates)

        filters = QHBoxLayout()
        self.account_filter = ChoiceBox({None: "Todas las cuentas"}, self)
        self.group_filter = ChoiceBox({None: "Todos los grupos"} | KAKEIBO_GROUP_LABELS, self)
        self.category_filter = ChoiceBox({None: "Todas las categorías"}, self)
        for box in (self.account_filter, self.group_filter, self.category_filter):
            filters.addWidget(box, 1)
            box.currentIndexChanged.connect(self.reload)
        self.page_layout.addLayout(filters)

        self.range_box.currentIndexChanged.connect(self._apply_range)
        for edit in (self.from_edit, self.to_edit):
            edit.setEnabled(False)
            edit.dateChanged.connect(self._apply_custom_dates)
        self.export_button.clicked.connect(self._export)

    def _apply_range(self) -> None:
        is_custom = self.range_box.value() == CUSTOM_RANGE
        self.from_edit.setEnabled(is_custom)
        self.to_edit.setEnabled(is_custom)
        self.reload()

    def _apply_custom_dates(self) -> None:
        if self.range_box.value() == CUSTOM_RANGE:
            self.reload()

    def current_filter(self) -> ReportFilter:
        name = self.range_box.value()
        if name != CUSTOM_RANGE:
            start, end = range_dates(name, business_today())
            self.from_edit.set_value(start)
            self.to_edit.set_value(end)
        return ReportFilter(
            start_date=self.from_edit.value(),
            end_date=self.to_edit.value(),
            account_id=self.account_filter.value(),
            kakeibo_group=self.group_filter.value(),
            category_id=self.category_filter.value(),
        )

    def reload(self) -> None:
        services, criteria = self.services, self.current_filter()
        currency = CurrencyUnit(self._context.settings.general.base_currency)
        # Until the new report arrives, exporting would save the previous one.
        self._report = None
        self.export_button.setEnabled(False)
        self.load(
            lambda: (
                MovementLookups.load(services),
                services.reports.generate(criteria, currency),
            ),
            lambda result: self._show_report(*result),
        )

    def _show_report(self, lookups: MovementLookups, report: ReportDTO) -> None:
        self._report = report
        self.export_button.setEnabled(True)
        self.account_filter.set_choices(
            {None: "Todas las cuentas"} | {a.id: a.name for a in lookups.accounts}
        )
        self.category_filter.set_choices(
            {None: "Todas las categorías"} | {c.id: c.name for c in lookups.categories}
        )
        expense_only = report.criteria.is_expense_only
        for column in (1, 3):
            self.months_table.setColumnHidden(column, expense_only)
        self.summary_label.setText(self._summarize(report))
        self.months_table.set_records(report.months)
        self.categories_table.set_records(report.categories)
        self.goals_table.set_records(report.goals)
        self._show_charts(
            evolution_chart(report.months, expense_only=expense_only),
            group_chart(report.groups),
            goals_chart(report.goals),
        )

    def _show_charts(self, *charts: Chart | None) -> None:
        views = (self.evolution_view, self.groups_view, self.goals_view)
        for view, chart in zip(views, charts, strict=True):
            view.set_chart(chart)

    @staticmethod
    def _summarize(report: ReportDTO) -> str:
        if report.criteria.is_expense_only:
            lines = [f"Gastos: {report.expense}"]
        else:
            lines = [
                f"Ingresos: {report.income} · Gastos: {report.expense} · Diferencia: {report.net}"
            ]
        if report.rates:
            rates = " · ".join(
                f"{rate.rate_type.value} ${format_decimal(rate.value_clp, 2)} "
                f"({format_date(rate.effective_date)})"
                for rate in report.rates[:4]
            )
            more = len(report.rates) - 4
            lines.append(f"Tasas usadas: {rates}" + (f" y {more} más" if more > 0 else ""))
        if report.unconverted:
            amounts = " y ".join(str(amount) for amount in report.unconverted)
            lines.append(f"Sin incluir por falta de tasa: {amounts}. Regístrala en Tasas.")
        return "\n".join(lines)

    def _export(self) -> None:
        report = self._report
        if report is None:
            return
        settings = self._context.settings
        folder = settings.ui.last_export_dir or QStandardPaths.writableLocation(
            QStandardPaths.StandardLocation.DocumentsLocation
        )
        criteria = report.criteria
        name = f"reporte_{criteria.start_date.isoformat()}_{criteria.end_date.isoformat()}"
        filters = {f"{item.label} (*{item.suffix})": item for item in EXPORT_FORMATS}
        chosen, selected = QFileDialog.getSaveFileName(
            self,
            "Exportar reporte",
            str(Path(folder) / name),
            ";;".join(filters),
        )
        if not chosen:
            return
        path = Path(chosen)
        by_suffix = {item.suffix: item for item in EXPORT_FORMATS}
        export_format = by_suffix.get(path.suffix.lower()) or filters.get(
            selected, EXPORT_FORMATS[0]
        )
        if path.suffix.lower() != export_format.suffix:
            path = path.with_name(path.name + export_format.suffix)
            # The system dialog only asked about the name without the suffix.
            if path.exists() and not confirm(
                self,
                "Exportar reporte",
                f"«{path.name}» ya existe. ¿Quieres reemplazarlo?",
                "Reemplazar",
            ):
                return
        self.run(self._saving(report, path, export_format, settings), self._finish_export)

    def _saving(
        self, report: ReportDTO, path: Path, export_format: ExportFormat, settings: AppSettings
    ) -> Callable[[], AppSettings]:
        config_file = self._context.paths.config_file

        def save() -> AppSettings:
            write_text_file(path, export_format.render(report), encoding=export_format.encoding)
            changes = {"ui": {"last_export_dir": str(path.parent)}}
            return save_preferences(config_file, settings, changes)

        return save

    def _finish_export(self, settings: AppSettings) -> None:
        apply_settings(self._context, settings)
        self.notified.emit(
            "Reporte exportado. Contiene datos financieros: guárdalo en un lugar seguro."
        )
