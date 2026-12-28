from __future__ import annotations

import csv
import json
from datetime import date
from decimal import Decimal
from io import StringIO
from unittest.mock import create_autospec

import pytest
from PySide6.QtCore import QEvent, QPointF, QSize, Qt
from PySide6.QtGui import QColor, QImage, QMouseEvent
from PySide6.QtWidgets import QApplication, QFileDialog

from money_console.application import (
    AccountInput,
    AllocationInput,
    BudgetInput,
    GoalInput,
    MovementInput,
)
from money_console.application.ports import ReportFilter
from money_console.config.settings import load_settings
from money_console.domain.enums import (
    AccountType,
    AllocationDirection,
    CurrencyUnit,
    KakeiboGroup,
    MovementKind,
)
from money_console.domain.period import Period
from money_console.presentation import file_dialogs
from money_console.presentation.charts import (
    ChartView,
    axis_ticks,
    evolution_chart,
    goals_chart,
    group_chart,
)
from money_console.presentation.dashboard_page import DashboardPage
from money_console.presentation.report_export import to_csv, to_json, to_text
from money_console.presentation.reports_page import CUSTOM_RANGE, ReportsPage, range_dates
from money_console.presentation.review_page import ReviewPage
from money_console.presentation.theme import shown_look
from money_console.presentation.widgets import confirm

CURRENT = Period.current()


@pytest.fixture
def data(context) -> dict[str, int]:
    services = context.services
    account = services.accounts.create(
        AccountInput(
            "Pesos", AccountType.CHECKING, CurrencyUnit.CLP, Decimal(1000), date(2026, 1, 1)
        )
    ).id
    dollars = services.accounts.create(
        AccountInput("USD", AccountType.CHECKING, CurrencyUnit.USD, Decimal(0), date(2026, 1, 1))
    ).id
    food = services.categories.create("=Comida", KakeiboGroup.SURVIVAL).id
    services.rates.register_manual(CurrencyUnit.USD, Decimal("900.5"), CURRENT.shift(-2).start)
    for account_id, kind, amount, category in (
        (account, MovementKind.INCOME, 5000, None),
        (account, MovementKind.EXPENSE, 1200, food),
        (dollars, MovementKind.EXPENSE, 2, food),
    ):
        services.movements.create(
            MovementInput(account_id, kind, Decimal(amount), CURRENT.start, category_id=category)
        )
    services.budgets.create(BudgetInput(CURRENT, Decimal(6000), category_id=food))
    goal = services.goals.create(GoalInput("Viaje", Decimal(1000), CurrencyUnit.CLP))
    services.goals.allocate(
        goal.id,
        AllocationInput(AllocationDirection.CONTRIBUTION, Decimal(250), CURRENT.start),
    )
    return {"account": account, "food": food}


def _open(window, settle, page_type):
    page = window.page(page_type)
    window.open_section(page.title)
    settle()
    return page


def test_dashboard_shows_the_current_situation(qtbot, window, data, settle) -> None:
    page = window.page(DashboardPage)
    assert window.navigation.currentRow() == 0
    page.reload()
    settle()
    # The figures count up to their value.
    tiles = (page.total_tile, page.income_tile, page.expense_tile, page.net_tile)
    figures = ["$2.999", "$5.000", "$3.001", "$1.999"]
    qtbot.waitUntil(lambda: [tile.value_label.text() for tile in tiles] == figures)
    assert "Debes $1.801" in page.total_tile.detail_label.text()
    assert page.accounts_table.model().rowCount() == 2
    assert page.budgets_table.model().rowCount() == 1
    assert page.goals_table.model().rowCount() == 1
    assert page.notice_label.isHidden()
    assert "ingresos $5.000, gastos $3.001" in page.chart.accessibleName()


def test_quick_actions(window, data, settle, open_form) -> None:
    page = window.page(DashboardPage)
    for button in (page.expense_button, page.income_button, page.transfer_button):
        button.click()
        open_form().reject()
        settle()
    page.review_button.click()
    settle()
    assert window.stack.currentWidget() is window.page(ReviewPage)


def test_reports_follow_the_filters(window, data, settle) -> None:
    page = _open(window, settle, ReportsPage)
    assert "Gastos: $3.001" in page.summary_label.text()
    assert "USD $900,5" in page.summary_label.text()
    assert page.months_table.model().rowCount() == 6
    assert not page.months_table.isColumnHidden(1)

    page.account_filter.set_value(data["account"])
    settle()
    assert "Gastos: $1.200" in page.summary_label.text()
    page.category_filter.set_value(data["food"])
    settle()
    assert "Ingresos" not in page.summary_label.text()
    assert page.months_table.isColumnHidden(1)
    assert page.goals_table.model().rowCount() == 0

    page.range_box.set_value(CUSTOM_RANGE)
    page.from_edit.set_value(CURRENT.shift(-1).start)
    page.to_edit.set_value(CURRENT.shift(-1).end)
    settle()
    assert "Gastos: $0" in page.summary_label.text()
    assert page.evolution_view.accessibleName() == "No hay ingresos ni gastos en estas fechas."


def test_range_dates() -> None:
    today = date(2026, 1, 31)
    assert range_dates("1", today) == (date(2026, 1, 1), today)
    assert range_dates("previous", today) == (date(2025, 12, 1), date(2025, 12, 31))
    assert range_dates("3", today) == (date(2025, 11, 1), today)
    assert range_dates("year", today) == (date(2026, 1, 1), date(2026, 12, 31))


def test_export_remembers_the_folder(window, context, data, settle, tmp_path, monkeypatch) -> None:
    page = _open(window, settle, ReportsPage)
    answers = [
        (str(tmp_path / "enero"), "Datos JSON (*.json)"),
        (str(tmp_path / "enero.TXT"), "Planilla CSV (*.csv)"),
        ("", ""),
    ]
    suggested = []

    def choose(_parent, _title, path, _filters):
        suggested.append(path)
        return answers.pop(0)

    monkeypatch.setattr(QFileDialog, "getSaveFileName", choose)
    for _ in range(3):
        page.export_button.click()
        settle()
    assert sorted(path.name for path in tmp_path.glob("enero*")) == ["enero.TXT", "enero.json"]
    assert json.loads((tmp_path / "enero.json").read_text(encoding="utf-8"))["type"] == "report"
    assert (tmp_path / "enero.TXT").read_text(encoding="utf-8").startswith("PERSONAL MONEY")
    assert suggested[1].startswith(str(tmp_path))
    assert load_settings(context.paths, env_files=(), environ={}).ui.last_export_dir == str(
        tmp_path
    )


def test_export_asks_before_replacing_a_completed_name(
    window, data, settle, tmp_path, monkeypatch
) -> None:
    page = _open(window, settle, ReportsPage)
    existing = tmp_path / "enero.json"
    existing.write_text("anterior", encoding="utf-8")
    monkeypatch.setattr(
        QFileDialog,
        "getSaveFileName",
        lambda *_args: (str(tmp_path / "enero"), "Datos JSON (*.json)"),
    )
    for accepted in (False, True):
        mocked = create_autospec(confirm, return_value=accepted)
        monkeypatch.setattr(file_dialogs, "confirm", mocked)
        page.export_button.click()
        settle()
        mocked.assert_called_once()
        assert (existing.read_text(encoding="utf-8") == "anterior") is not accepted


def test_export_formats(context, data) -> None:
    report = context.services.reports.generate(ReportFilter(CURRENT.start, CURRENT.end))
    content = json.loads(to_json(report))
    assert content["totals"]["expense"] == {"amount": "3001", "currency": "CLP"}
    assert content["exchange_rates"][0]["value_clp"] == "900.5"
    assert content["filters"]["start_date"] == CURRENT.start.isoformat()

    rows = list(csv.reader(StringIO(to_csv(report)), delimiter=";"))
    assert {len(row) for row in rows} == {5}
    assert ["total", "Gastos", "", "3001", "CLP"] in rows
    # A name that looks like a formula must reach the spreadsheet as text.
    assert ["categoria", "'=Comida", "Supervivencia", "3001", "CLP"] in rows
    assert any(row[0] == "tasa" and row[3] == "900,5" for row in rows)

    text = to_text(report)
    for expected in ("Diferencia", "$1.999", "=Comida", "$250 de $1.000", "TASAS USADAS"):
        assert expected in text

    only_food = context.services.reports.generate(
        ReportFilter(CURRENT.start, CURRENT.end, category_id=data["food"])
    )
    assert json.loads(to_json(only_food))["totals"]["income"] is None
    assert "Ingresos" not in to_csv(only_food) + to_text(only_food)


@pytest.mark.parametrize("months", [1, 12, 30])
@pytest.mark.parametrize("size", [QSize(420, 200), QSize(200, 140), QSize(40, 20)])
def test_charts_use_the_colors_of_the_theme(qtbot, context, data, months, size) -> None:
    report = context.services.reports.generate(
        ReportFilter(CURRENT.shift(1 - months).start, CURRENT.end)
    )
    theme = shown_look().chart
    view = ChartView("Sin datos")
    qtbot.addWidget(view)
    view.setMinimumSize(1, 1)
    view.resize(size)
    for chart, expected in (
        (evolution_chart(report.months), {theme.income, theme.expense}),
        (evolution_chart(report.months, expense_only=True), {theme.expense}),
        (group_chart(report.groups), {theme.expense}),
        (goals_chart(report.goals), {theme.goal}),
    ):
        view.set_chart(chart)
        image = view.grab().toImage()
        if size.width() < 200:
            continue  # Too small for a chart: it only must not fail.
        pixels = image.convertToFormat(QImage.Format.Format_RGB32).constBits().cast("I")
        assert expected <= {QColor(pixel).name() for pixel in set(pixels)}
        assert view.accessibleName() == chart.description


@pytest.mark.parametrize(
    ("highest", "expected"),
    [
        (1, [0, 0.2, 0.4, 0.6, 0.8, 1]),
        (1_300_000, [0, 500_000, 1_000_000]),
        (980, [0, 200, 400, 600, 800]),
    ],
)
def test_axis_uses_round_values(highest, expected) -> None:
    assert axis_ticks(highest) == pytest.approx(expected)


def test_empty_charts(context) -> None:
    report = context.services.reports.generate(ReportFilter(CURRENT.start, CURRENT.end))
    assert evolution_chart(report.months) is None
    assert group_chart(report.groups) is None
    assert goals_chart(report.goals) is None


def _move(view: ChartView, place: QPointF) -> None:
    event = QMouseEvent(
        QEvent.Type.MouseMove,
        place,
        view.mapToGlobal(place),
        Qt.MouseButton.NoButton,
        Qt.MouseButton.NoButton,
        Qt.KeyboardModifier.NoModifier,
    )
    QApplication.sendEvent(view, event)


def test_charts_tell_the_figures_under_the_mouse(qtbot, context, data) -> None:
    report = context.services.reports.generate(ReportFilter(CURRENT.shift(-2).start, CURRENT.end))
    view = ChartView("Sin datos")
    qtbot.addWidget(view)
    view.resize(500, 300)
    view.show()
    last = report.months[-1]
    evolution = evolution_chart(report.months)
    assert f"Ingresos: {last.income}\nGastos: {last.expense}" in evolution.tips[-1]
    only_expense = evolution_chart(report.months, expense_only=True)
    assert "Ingresos" not in only_expense.tips[-1]
    for chart, count in (
        (evolution, len(report.months)),
        (group_chart(report.groups), len(report.groups)),
        (goals_chart(report.goals), len(report.goals)),
    ):
        view.set_chart(chart)
        view.grab()
        assert len(chart.tips) == len(view.zones) == count
        _move(view, view.zones[-1].center())
        assert view.hovered == count - 1
        view.grab()
        QApplication.sendEvent(view, QEvent(QEvent.Type.Leave))
        assert view.hovered == -1
    view.set_chart(None)
    _move(view, QPointF(200, 100))
    assert view.hovered == -1
