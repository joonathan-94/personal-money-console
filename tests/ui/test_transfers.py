from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from money_console.application import AccountInput
from money_console.domain.enums import AccountType, CurrencyUnit, KakeiboGroup, MovementKind
from money_console.presentation import movements_page, pages
from money_console.presentation.movements_page import MovementsPage

pytestmark = pytest.mark.ui


def _account(context, name, account_type, currency=CurrencyUnit.CLP):
    return context.services.accounts.create(
        AccountInput(name, account_type, currency, Decimal(100000), date(2026, 1, 1))
    ).id


def _balances(context) -> dict[str, str]:
    return {a.name: str(a.balance) for a in context.services.accounts.list_all()}


def test_withdrawal_edit_delete_and_restore(
    window, context, open_form, settle, monkeypatch
) -> None:
    bank = _account(context, "Banco", AccountType.CHECKING)
    cash = _account(context, "Billetera", AccountType.CASH)
    category = context.services.categories.create("Comisiones", KakeiboGroup.EXTRA)

    window.register_transfer(withdrawal=True)
    form = open_form()
    assert (form.from_box.count(), form.to_box.count()) == (1, 1)
    assert (form.from_box.value(), form.to_box.value()) == (bank, cash)
    assert not form.form.isRowVisible(form.received_edit)
    form.amount_edit.setText("20.000")
    form.fee_edit.setText("500")
    form.submit()
    assert "comisión" in form.error_label.text()
    form.fee_category_box.set_value(category.id)
    form.submit()
    settle()
    assert _balances(context) == {"Banco": "$79.500", "Billetera": "$120.000"}

    page = window.page(MovementsPage)
    row = next(i for i, m in enumerate(page.table.records) if m.kind is MovementKind.TRANSFER_IN)
    page.table.selectRow(row)
    assert "Desde Banco" in page.detail_label.text()
    page.edit_button.click()
    form = open_form()
    assert (form.amount_edit.text(), form.fee_edit.text()) == ("20.000", "500")
    form.fee_edit.clear()
    form.amount_edit.setText("30.000")
    form.submit()
    settle()
    assert _balances(context) == {"Banco": "$70.000", "Billetera": "$130.000"}

    questions: list[str] = []
    monkeypatch.setattr(
        movements_page, "confirm", lambda *args, **_options: questions.append(args[2]) or True
    )
    page.table.selectRow(0)
    page.delete_button.click()
    settle()
    assert "transferencia completa" in questions[0]
    assert _balances(context) == {"Banco": "$100.000", "Billetera": "$100.000"}
    page.deleted_check.setChecked(True)
    settle()
    page.table.selectRow(0)
    page.delete_button.click()
    settle()
    assert _balances(context) == {"Banco": "$70.000", "Billetera": "$130.000"}


def test_new_forms_avoid_a_conversion_by_default(window, context, open_form) -> None:
    _account(context, "Ahorro dólares", AccountType.SAVINGS, CurrencyUnit.USD)
    bank = _account(context, "Banco", AccountType.CHECKING)
    _account(context, "Billete USD", AccountType.CASH, CurrencyUnit.USD)
    cash = _account(context, "Billetera", AccountType.CASH)
    for withdrawal in (False, True):
        window.register_transfer(withdrawal=withdrawal)
        form = open_form()
        assert (form.from_box.value(), form.to_box.value()) == (bank, cash)
        form.reject()


def test_cross_currency_form_shows_the_calculated_amount(
    window, context, open_form, settle, qtbot
) -> None:
    _account(context, "Banco", AccountType.CHECKING)
    _account(context, "Dólares", AccountType.SAVINGS, CurrencyUnit.USD)
    window.register_transfer()
    form = open_form()
    assert form.form.isRowVisible(form.received_edit)
    form.amount_edit.setText("10.000")
    qtbot.waitUntil(lambda: "No hay una tasa USD" in form.quote_label.text())

    context.services.rates.register_manual(CurrencyUnit.USD, Decimal("950.5"), date(2026, 1, 1))
    form.amount_edit.setText("20.000")
    qtbot.waitUntil(lambda: form.received_edit.placeholderText() == "21,04")
    form.received_edit.setText("20,50")
    form.submit()
    settle()
    assert _balances(context)["Dólares"] == "USD 100.020,50"

    window.page(MovementsPage).table.selectRow(0)
    window.page(MovementsPage).edit_button.click()
    assert open_form().received_edit.text() == "20,5"


def test_transfer_needs_two_accounts(window, context, settle, monkeypatch) -> None:
    messages: list[str] = []
    monkeypatch.setattr(pages, "confirm", lambda *args, **_options: messages.append(args[2]))
    _account(context, "Banco", AccountType.CHECKING)
    window.register_transfer()
    settle()
    window.register_transfer(withdrawal=True)
    settle()
    assert "dos cuentas" in messages[0]
    assert "efectivo" in messages[1]
