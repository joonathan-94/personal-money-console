from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal

import pytest
from PySide6.QtCore import Qt

from money_console.application import AccountInput, ConfirmInput, RecurringInput
from money_console.domain.enums import (
    AccountType,
    CurrencyUnit,
    Frequency,
    KakeiboGroup,
    RecurringKind,
)
from money_console.domain.period import business_today
from money_console.presentation import pages, recurring_page
from money_console.presentation.dashboard_page import DashboardPage
from money_console.presentation.formatting import format_date, format_days_left
from money_console.presentation.recurring_page import RecurringPage

pytestmark = pytest.mark.ui

TODAY = business_today()
MONTHLY, WEEKLY = Frequency.MONTHLY, Frequency.WEEKLY


@pytest.fixture
def accounts(context) -> dict[str, int]:
    return {
        name: context.services.accounts.create(
            AccountInput(name, account_type, CurrencyUnit.CLP, Decimal(0), date(2026, 1, 1))
        ).id
        for name, account_type in (
            ("Banco", AccountType.CHECKING),
            ("Ahorro", AccountType.SAVINGS),
            ("Tarjeta", AccountType.CREDIT),
        )
    }


@pytest.fixture
def home(context) -> int:
    return context.services.categories.create("Vivienda", KakeiboGroup.SURVIVAL).id


@pytest.fixture
def add(context, accounts, home):
    def create(name="Arriendo", next_on=TODAY, frequency=MONTHLY, amount=385_000) -> int:
        return context.services.recurring.create(
            RecurringInput(
                name,
                RecurringKind.EXPENSE,
                Decimal(amount),
                accounts["Banco"],
                frequency,
                next_on,
                category_id=home,
            )
        )

    return create


@pytest.fixture
def page(window, settle) -> RecurringPage:
    window.open_section("Recurrentes")
    settle()
    return window.page(RecurringPage)


def _rows(table) -> list[list[str]]:
    model = table.model()
    return [
        [model.index(row, column).data() for column in range(model.columnCount())]
        for row in range(model.rowCount())
    ]


def _labels(box) -> list[str]:
    return [box.itemText(row) for row in range(box.count())]


def test_create_confirm_and_skip(page, accounts, home, open_form, settle, context) -> None:
    assert page.empty_state.isVisible() and page.table.isHidden()
    page.empty_state.buttons[0].click()
    form = open_form()
    form.name_edit.setText("Arriendo")
    form.amount_edit.setText("385.000")
    form.submit()
    assert "categoría" in form.error_label.text()
    form.category_box.set_value(home)
    form.account_box.set_value(accounts["Banco"])
    form.frequency_box.set_value(WEEKLY)
    form.submit()
    settle()
    assert _rows(page.table) == [
        ["Arriendo", "Gasto", "Banco", "Cada semana", format_date(TODAY), "-$385.000"]
    ]
    assert len(_rows(page.upcoming_table)) == 5
    assert not page.confirm_button.isEnabled()

    page.upcoming_table.selectRow(0)
    page.confirm_button.click()
    form = open_form()
    assert (form.amount_edit.text(), form.date_edit.value()) == ("385.000", TODAY)
    form.amount_edit.setText("391.500")
    form.submit()
    settle()
    (movement,) = context.services.movements.search().items
    assert (movement.description, movement.amount.amount) == ("Arriendo", 391_500)
    assert _rows(page.upcoming_table)[0][:2] == [
        format_date(TODAY + timedelta(days=7)),
        "En 7 días",
    ]

    page.upcoming_table.selectRow(0)
    page.skip_button.click()
    settle()
    assert len(_rows(page.upcoming_table)) == 3
    assert context.services.movements.search().total == 1


def test_the_form_asks_only_what_each_kind_needs(page, accounts, home, open_form) -> None:
    page.new_button.click()
    form = open_form()
    assert form.category_box.isVisible() and form.to_account_box.isHidden()
    form.kind_box.set_value(RecurringKind.INCOME)
    assert form.category_box.isHidden() and form.to_account_box.isHidden()
    assert _labels(form.account_box) == ["Banco (CLP)", "Ahorro (CLP)"]
    form.kind_box.set_value(RecurringKind.TRANSFER)
    assert form.category_box.isHidden() and form.to_account_box.isVisible()
    assert form.account_label.text() == "Desde:"
    for source in accounts.values():
        form.account_box.set_value(source)
        assert form.to_account_box.value() not in (None, source)

    assert not form.end_edit.isEnabled()
    form.end_check.setChecked(True)
    assert form.end_edit.isEnabled()
    for frequency, day, text in (
        (MONTHLY, date(2027, 1, 5), "Todos los meses, el día 5."),
        (MONTHLY, date(2027, 1, 31), "el último si el mes es más corto"),
        (WEEKLY, date(2027, 1, 4), "Todas las semanas, el lunes."),
        (Frequency.YEARLY, date(2027, 3, 31), "Todos los años, el 31 de marzo."),
    ):
        form.frequency_box.set_value(frequency)
        form.next_edit.set_value(day)
        assert text in form.hint_label.text()


def test_edit_a_transfer(page, context, accounts, open_form, settle) -> None:
    context.services.recurring.create(
        RecurringInput(
            "Ahorro del mes",
            RecurringKind.TRANSFER,
            Decimal(90_000),
            accounts["Banco"],
            MONTHLY,
            TODAY,
            TODAY + timedelta(days=400),
            to_account_id=accounts["Ahorro"],
        )
    )
    page.reload()
    settle()
    page.table.selectRow(0)
    page.edit_button.click()
    form = open_form()
    assert form.kind_box.value() is RecurringKind.TRANSFER
    assert (form.account_box.value(), form.to_account_box.value()) == (
        accounts["Banco"],
        accounts["Ahorro"],
    )
    assert form.end_edit.value() == TODAY + timedelta(days=400)
    form.end_check.setChecked(False)
    form.amount_edit.setText("95.000")
    form.submit()
    settle()
    row = _rows(page.table)[0]
    assert (row[2], row[5]) == ("Banco → Ahorro", "$95.000")
    assert context.services.recurring.get_page().items[0].ends_on is None


def test_pause_history_and_delete(page, add, context, open_form, settle, monkeypatch) -> None:
    item_id = add(next_on=TODAY - timedelta(days=3), frequency=WEEKLY)
    context.services.recurring.skip(item_id, TODAY - timedelta(days=3))
    page.reload()
    settle()
    assert not page.toggle_button.isEnabled()
    page.table.selectRow(0)
    page.history_button.click()
    form = open_form()
    assert _rows(form.table) == [[format_date(TODAY - timedelta(days=3)), "Omitida", "—"]]
    form.table.selectRow(0)
    form.submit()
    settle()
    assert _rows(page.upcoming_table)[0][1] == "Atrasado 3 días"

    page.toggle_button.click()
    settle()
    assert (_rows(page.table)[0][4], page.toggle_button.text()) == ("En pausa", "Reanudar")
    assert _rows(page.upcoming_table) == []
    page.toggle_button.click()
    settle()
    assert page.toggle_button.text() == "Pausar"

    questions = []
    monkeypatch.setattr(
        recurring_page, "confirm", lambda *args, **_options: questions.append(args) or True
    )
    page.delete_button.click()
    settle()
    assert "no cambian" in questions[0][2]
    assert page.empty_state.isVisible()


def test_history_explains_why_a_date_stays_registered(
    page, add, context, open_form, settle
) -> None:
    item_id = add()
    context.services.recurring.confirm(item_id, TODAY, ConfirmInput(Decimal(385_000), TODAY))
    page.reload()
    settle()
    page.table.selectRow(0)
    page.history_button.click()
    form = open_form()
    form.table.selectRow(0)
    form.submit()
    settle()
    assert form.isVisible() and "elimínalo primero" in form.error_label.text()


def test_home_shows_the_next_dates_and_registers_them(
    window, add, open_form, settle, context, qtbot
) -> None:
    home_page = window.page(DashboardPage)
    strip = home_page.upcoming_strip
    home_page.reload()
    settle()
    assert strip.isHidden(), "Who does not use it sees the same home as always."

    add("Internet", TODAY - timedelta(days=1), amount=21_990)
    add("Un nombre bastante largo que no cabe entero en el botón de la franja")
    add("Seguro", TODAY + timedelta(days=1))
    add("Gimnasio", TODAY + timedelta(days=9))
    home_page.reload()
    settle()
    first, second, third = strip.date_buttons
    assert first.when_label.text() == "Atrasado 1 día · -$21.990"
    assert (first.name_label.text(), third.name_label.text()) == ("Internet", "Seguro")
    assert second.name_label.text().endswith("…") and "no cabe entero" in second.toolTip()
    assert strip.count_label.text() == "1 sin confirmar"

    qtbot.mouseClick(first, Qt.MouseButton.LeftButton)
    open_form().submit()
    settle()
    assert context.services.movements.search().items[0].occurred_on == TODAY - timedelta(days=1)
    assert third.name_label.text() == "Gimnasio"
    strip.all_button.click()
    settle()
    assert window.stack.currentWidget().title == "Recurrentes"


def test_it_needs_an_account(page, settle, monkeypatch, window) -> None:
    monkeypatch.setattr(pages, "confirm", lambda *_args, **_options: True)
    page.new_button.click()
    settle()
    assert window.stack.currentWidget().title == "Cuentas"


def test_how_far_a_date_is() -> None:
    texts = [format_days_left(days) for days in (-12, -1, 0, 1, 2, 30)]
    assert texts == [
        "Atrasado 12 días",
        "Atrasado 1 día",
        "Hoy",
        "Mañana",
        "En 2 días",
        "En 30 días",
    ]
