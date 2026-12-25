from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from money_console.application import AccountInput, BudgetInput, MovementInput, TransferInput
from money_console.domain.enums import AccountType, CurrencyUnit, KakeiboGroup, MovementKind
from money_console.domain.period import Period
from money_console.presentation import budgets_page, goals_page
from money_console.presentation.budgets_page import BudgetsPage
from money_console.presentation.goals_page import GoalsPage
from money_console.presentation.widgets import NEGATIVE_COLOR

pytestmark = pytest.mark.ui


def _open(window, settle, page_type):
    page = next(page for page in window.pages if isinstance(page, page_type))
    window.navigation.setCurrentRow(window.pages.index(page))
    settle()
    return page


def _account(context, name):
    return context.services.accounts.create(
        AccountInput(name, AccountType.SAVINGS, CurrencyUnit.CLP, Decimal(0), date(2026, 1, 1))
    ).id


def _texts(table, row=0) -> list[str]:
    model = table.model()
    return [model.index(row, column).data() for column in range(model.columnCount())]


def test_budget_forms_and_alerts(window, context, open_form, settle, monkeypatch) -> None:
    account = _account(context, "Banco")
    category = context.services.categories.create("Café", KakeiboGroup.OPTIONAL).id
    page = _open(window, settle, BudgetsPage)
    assert "No hay presupuestos" in page.summary_label.text()
    page.new_button.click()
    form = open_form()
    assert form.scope_box.count() == 5
    form.scope_box.set_value(category)
    form.amount_edit.setText("10.000")
    form.submit()
    settle()
    assert _texts(page.table) == ["Café", "$10.000", "$0", "$10.000", "0 %", "Dentro del límite"]

    context.services.movements.create(
        MovementInput(
            account,
            MovementKind.EXPENSE,
            Decimal(9000),
            Period.current().start,
            category_id=category,
        )
    )
    page.reload()
    settle()
    assert _texts(page.table)[4:] == ["90 %", "Cerca del límite"]
    page.table.selectRow(0)
    page.edit_button.click()
    form = open_form()
    form.amount_edit.setText("8.000")
    form.submit()
    settle()
    assert _texts(page.table)[3:] == ["-$1.000", "112,5 %", "Superado"]
    assert page.table.records[0].alert in budgets_page.ALERT_COLORS
    assert budgets_page.ALERT_COLORS[page.table.records[0].alert] == NEGATIVE_COLOR
    assert not page.close_button.isEnabled()

    page.new_button.click()
    assert open_form().scope_box.count() == 4
    open_form().reject()
    monkeypatch.setattr(budgets_page, "confirm", lambda *_: True)
    page.delete_button.click()
    settle()
    assert not page.table.records


def test_closing_and_reopening_a_month(window, context, settle, monkeypatch) -> None:
    monkeypatch.setattr(budgets_page, "confirm", lambda *_: True)
    previous = Period.current().shift(-1)
    context.services.budgets.create(
        BudgetInput(previous, Decimal(100), kakeibo_group=KakeiboGroup.EXTRA)
    )
    page = _open(window, settle, BudgetsPage)
    page.previous_button.click()
    settle()
    page.table.selectRow(0)
    page.close_button.click()
    settle()
    assert "Mes cerrado" in page.summary_label.text()
    assert page.close_button.text() == "Reabrir mes"
    assert not (page.new_button.isEnabled() or page.edit_button.isEnabled())
    page.close_button.click()
    settle()
    assert page.close_button.text() == "Cerrar mes"
    assert page.new_button.isEnabled()
    page.current_button.click()
    settle()
    assert page.period == Period.current()


def test_virtual_goal_flow(window, context, open_form, settle, monkeypatch) -> None:
    monkeypatch.setattr(goals_page, "confirm", lambda *_: True)
    page = _open(window, settle, GoalsPage)
    page.new_button.click()
    form = open_form()
    form.name_edit.setText("Viaje")
    form.amount_edit.setText("1.000")
    form.submit()
    settle()
    page.table.selectRow(0)
    for button, amount in ((page.contribute_button, "600"), (page.withdraw_button, "100")):
        button.click()
        form = open_form()
        assert not form.form.isRowVisible(form.movement_box)
        form.amount_edit.setText(amount)
        form.submit()
        settle()
    assert _texts(page.table)[1:6] == ["Virtual", "$1.000", "$500", "$500", "50 %"]
    assert {row[3] for row in map(lambda r: _texts(page.history_table, r), range(2))} == {
        "+$600",
        "-$100",
    }

    page.history_table.selectRow(
        next(i for i, a in enumerate(page.history_table.records) if a.amount.amount == 100)
    )
    page.remove_button.click()
    settle()
    assert _texts(page.table)[3] == "$600"
    page.close_button.click()
    settle()
    assert not page.table.records
    page.finished_check.setChecked(True)
    settle()
    page.table.selectRow(0)
    assert not page.contribute_button.isEnabled()
    page.reopen_button.click()
    settle()
    assert _texts(page.table)[7] == "En curso"


def test_goal_with_account_links_movements(window, context, open_form, settle, monkeypatch) -> None:
    messages: list[str] = []
    monkeypatch.setattr(
        goals_page.QMessageBox, "information", lambda *args: messages.append(args[2])
    )
    bank, savings = _account(context, "Banco"), _account(context, "Ahorro")
    page = _open(window, settle, GoalsPage)
    page.new_button.click()
    form = open_form()
    form.name_edit.setText("Casa")
    form.account_box.set_value(savings)
    assert not form.currency_box.isEnabled()
    form.amount_edit.setText("5.000")
    form.submit()
    settle()
    page.table.selectRow(0)
    page.contribute_button.click()
    settle()
    assert "«Ahorro»" in messages[0]

    context.services.transfers.create(TransferInput(bank, savings, Decimal(2000), date(2026, 6, 1)))
    page.contribute_button.click()
    form = open_form()
    assert form.amount_edit.text() == "2.000"
    form.submit()
    settle()
    assert _texts(page.table)[3] == "$2.000"
    assert page.warning_label.isHidden()

    context.services.transfers.create(TransferInput(savings, bank, Decimal(1), date(2026, 6, 2)))
    page.reload()
    settle()
    assert "Ahorro" in page.warning_label.text()
    assert not page.warning_label.isHidden()
