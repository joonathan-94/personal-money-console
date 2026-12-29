from __future__ import annotations

from dataclasses import replace
from datetime import date, timedelta
from decimal import Decimal

import pytest

from money_console.application import AccountInput, MovementInput
from money_console.domain.credit_card import CardEntry, CardTerms
from money_console.domain.enums import AccountType, CurrencyUnit, KakeiboGroup, MovementKind
from money_console.domain.money import Money
from money_console.domain.period import business_today
from money_console.presentation import pages
from money_console.presentation.card_panel import StatementDialog
from money_console.presentation.dashboard_page import DashboardPage
from money_console.presentation.formatting import format_date
from money_console.presentation.movement_dialog import describe_purchase
from money_console.presentation.movements_page import MovementsPage
from money_console.presentation.pages import AccountsPage
from money_console.presentation.palettes import TextSize, ThemeName, Vision
from money_console.presentation.recurring_page import RecurringPage
from money_console.presentation.stat_tile import StatTile
from money_console.presentation.theme import apply_theme

pytestmark = pytest.mark.ui

TODAY = business_today()
CLP, USD = CurrencyUnit.CLP, CurrencyUnit.USD
# Whatever the day is, the latest statement closed yesterday.
CLOSED = TODAY - timedelta(days=1)
TERMS = CardTerms(CLOSED.day, 15, Money(Decimal(500_000), CLP), Decimal(5))


@pytest.fixture
def category(context) -> int:
    return context.services.categories.create("Compras", KakeiboGroup.OPTIONAL).id


@pytest.fixture
def add_account(context):
    def add(name, account_type=AccountType.CREDIT, currency=CLP, card=None) -> int:
        data = AccountInput(name, account_type, currency, Decimal(0), date(2020, 1, 1), card=card)
        return context.services.accounts.create(data).id

    return add


@pytest.fixture
def bank(add_account) -> int:
    return add_account("Banco", AccountType.CHECKING)


@pytest.fixture
def card(add_account) -> int:
    return add_account("Visa", card=TERMS)


@pytest.fixture
def buy(context, category):
    def add(account_id, amount, day=CLOSED, installments=None) -> int:
        return context.services.movements.create(
            MovementInput(
                account_id,
                MovementKind.EXPENSE,
                Decimal(amount),
                day,
                "Lentes",
                category_id=category,
                installments=installments,
            )
        ).id

    return add


@pytest.fixture
def show(window, settle):
    def open_page(page_class):
        window.open_section(page_class.title)
        window.page(page_class).reload()
        settle()
        return window.page(page_class)

    return open_page


def _amount(tile: StatTile) -> str:
    """The figure counts up on the screen, but its name already has the final amount."""
    return tile.accessibleName().split(": ")[1]


def test_only_a_credit_card_asks_for_its_dates(context, show, open_form, settle) -> None:
    page = show(AccountsPage)
    page.new_button.click()
    form = open_form()
    assert not form.form.isRowVisible(form.card_check)
    form.type_box.set_value(AccountType.CREDIT)
    assert form.form.isRowVisible(form.card_check)
    assert not form.form.isRowVisible(form.closing_edit)
    form.card_check.setChecked(True)
    form.name_edit.setText("Visa")
    form.closing_edit.setValue(20)
    form.due_edit.setValue(5)
    form.limit_edit.setText("800.000")
    form.minimum_edit.setText("120")
    closing = CardTerms(20, 5).statement_of(TODAY).closing
    assert format_date(closing) in form.cycle_label.text()
    form.submit()
    assert "hasta 100" in form.error_label.text()
    form.minimum_edit.setText("2,5")
    form.submit()
    settle()
    saved = context.services.accounts.list_all()[0]
    assert saved.card == CardTerms(20, 5, Money(Decimal(800_000), CLP), Decimal("2.5"))

    page.table.selectRow(0)
    page.edit_button.click()
    form = open_form()
    assert (form.closing_edit.value(), form.due_edit.value()) == (20, 5)
    assert (form.limit_edit.text(), form.minimum_edit.text()) == ("800.000", "2,5")
    form.card_check.setChecked(False)
    form.submit()
    settle()
    assert context.services.accounts.list_all()[0].card is None
    assert "día de corte" in page.card_panel.hint_label.text()
    assert page.card_panel.hint_label.isVisible()
    assert not page.card_panel.pay_button.isVisible()


def test_the_panel_follows_the_chosen_card(add_account, bank, card, buy, show) -> None:
    other = add_account("Otra", card=replace(TERMS, credit_limit=None, minimum_percent=None))
    add_account("Sin fechas")
    buy(card, 90_000, installments=3)
    buy(card, 10_000, day=TODAY)
    panel = (page := show(AccountsPage)).card_panel
    page.table.select(card)
    assert panel.title_label.text() == "Visa"
    assert [_amount(tile) for tile in panel._tiles] == [
        "$30.000",
        "$40.000",
        "$400.000",
        "$1.500",
    ]
    assert "$30.000 en cuotas después" in panel.next_tile.detail_label.text()
    page.table.select(other)
    assert (panel.title_label.text(), _amount(panel.pay_tile)) == ("Otra", "$0")
    assert "Al día" in panel.pay_tile.detail_label.text()
    assert not panel.limit_tile.isVisible()
    assert not panel.minimum_tile.isVisible()
    assert not panel.pay_button.isEnabled(), "Nothing is owed."
    # Another kind of account leaves the first card with dates.
    page.table.select(bank)
    assert panel.title_label.text() == "Visa"


def test_without_cards_there_is_no_panel(bank, show) -> None:
    assert not show(AccountsPage).card_panel.isVisible()


def test_paying_the_card_is_already_filled_in(
    context, add_account, bank, card, buy, show, open_form, settle
) -> None:
    add_account("Ahorro", AccountType.SAVINGS)
    buy(card, 40_000)
    page = show(AccountsPage)
    page.card_panel.pay_button.click()
    form = open_form()
    assert form.windowTitle() == "Pagar tarjeta"
    assert (form.from_box.value(), form.to_box.value(), form.to_box.count()) == (bank, card, 1)
    assert "Visa" not in [form.from_box.itemText(i) for i in range(form.from_box.count())]
    assert (form.amount_edit.text(), form.description_edit.text()) == ("40.000", "Pago de Visa")
    form.submit()
    settle()
    assert context.services.accounts.get(card).balance.is_zero
    assert _amount(page.card_panel.pay_tile) == "$0"
    assert not page.card_panel.pay_button.isEnabled()


def test_a_payment_in_advance_has_no_amount(bank, card, buy, show, open_form) -> None:
    buy(card, 40_000, day=TODAY)
    show(AccountsPage).card_panel.pay_button.click()
    assert open_form().amount_edit.text() == ""


def test_the_amount_goes_where_its_currency_is(
    context, add_account, bank, buy, show, open_form
) -> None:
    dollars = add_account("Dólares", AccountType.SAVINGS, USD)
    foreign = add_account("Mastercard", currency=USD, card=CardTerms(CLOSED.day, 15))
    context.services.rates.register_manual(USD, Decimal(900), date(2020, 1, 1))
    buy(foreign, 50)
    show(AccountsPage).card_panel.pay_button.click()
    form = open_form()
    assert (form.from_box.value(), form.amount_edit.text()) == (dollars, "50")
    form.from_box.set_value(bank)
    assert (form.amount_edit.text(), form.received_edit.text()) == ("", "50")
    form.from_box.set_value(dollars)
    assert (form.amount_edit.text(), form.received_edit.text()) == ("50", "")


def test_without_own_money_it_says_what_is_missing(card, buy, show, settle, monkeypatch) -> None:
    buy(card, 40_000)
    asked = []
    monkeypatch.setattr(pages, "confirm", lambda _parent, *texts, **_: asked.append(texts))
    show(AccountsPage).card_panel.pay_button.click()
    settle()
    assert "una cuenta activa con dinero tuyo" in asked[0][1]


def test_the_statements_can_be_visited(bank, card, buy, show, settle) -> None:
    buy(card, 90_000, installments=3)
    page = show(AccountsPage)
    page.card_panel.statements_button.click()
    settle()
    dialog = page.findChild(StatementDialog)
    table = dialog.table
    assert dialog.title_label.text() == f"Cerró el {format_date(CLOSED)}"
    assert [table.model().index(0, column).data() for column in range(4)] == [
        format_date(CLOSED),
        "Lentes",
        "1 de 3",
        "$30.000",
    ]
    assert dialog.previous_label.text() == "Saldo anterior: $0"
    dialog.next_button.click()
    settle()
    assert "lo que va hasta hoy" in dialog.title_label.text()
    assert dialog.previous_label.text() == "Saldo anterior: $30.000"
    dialog.next_button.click()
    settle()
    assert "solo las cuotas" in dialog.title_label.text()
    assert (dialog.previous_label.text(), dialog.total_label.text()) == ("", "Total: $30.000")
    assert not dialog.next_button.isEnabled()
    dialog.previous_button.click()
    settle()
    assert "lo que va hasta hoy" in dialog.title_label.text()


def test_a_purchase_can_be_paid_in_installments(
    window, context, bank, card, category, show, open_form, settle
) -> None:
    window.register(MovementKind.EXPENSE)
    form = open_form()
    form.account_box.set_value(bank)
    assert not form.form.isRowVisible(form.installments_edit)
    form.account_box.set_value(card)
    assert form.form.isRowVisible(form.installments_edit)
    form.amount_edit.setText("100.000")
    form.installments_edit.setValue(3)
    assert "Una cuota de $33.334 y 2 de $33.333" in form.card_label.text()
    form.category_box.set_value(category)
    form.submit(stay_open=True)
    settle()
    assert form.installments_edit.value() == 1

    # What was chosen for a card does not count in another account.
    form.amount_edit.setText("5.000")
    form.installments_edit.setValue(6)
    form.account_box.set_value(bank)
    form.category_box.set_value(category)
    form.submit()
    settle()
    movements = context.services.movements.search().items
    assert {m.amount.amount: m.installments for m in movements} == {100_000: 3, 5_000: None}

    page = show(MovementsPage)
    page.table.select(next(m.id for m in movements if m.installments))
    assert "En 3 cuotas" in page.detail_label.text()
    page.edit_button.click()
    assert open_form().installments_edit.value() == 3


def test_installments_can_be_corrected_without_the_dates_of_the_card(
    context, add_account, category, buy, show, open_form, settle
) -> None:
    plain = add_account("Sin fechas")
    movement = buy(plain, 60_000, installments=6)
    page = show(MovementsPage)
    page.table.select(movement)
    page.edit_button.click()
    form = open_form()
    assert form.form.isRowVisible(form.installments_edit)
    assert not form.form.isRowVisible(form.card_label)
    form.submit()
    settle()
    assert context.services.movements.get(movement).installments == 6


def test_what_is_said_of_a_purchase() -> None:
    terms = CardTerms(25, 10)

    def describe(amount: int, installments: int) -> str:
        entry = CardEntry(date(2026, 12, 26), Money(Decimal(amount), CLP), installments)
        return describe_purchase(terms, entry)

    assert describe(90_000, 1) == (
        "Entra en el estado que cierra el 25-01-2027 y se paga hasta el 10-02-2027."
    )
    assert describe(90_000, 3) == (
        "3 cuotas de $30.000. La primera entra en el estado que cierra el 25-01-2027."
    )


def test_large_text_is_not_cut_when_the_rows_appear(
    qapp, window, bank, card, category, open_form, qtbot
) -> None:
    apply_theme(qapp, ThemeName.DARK, Vision(TextSize.EXTRA))
    window.register(MovementKind.EXPENSE)
    form = open_form()
    form.account_box.set_value(bank)
    before = form.height()
    form.amount_edit.setText("100.000")
    form.account_box.set_value(card)
    form.installments_edit.setValue(3)
    qtbot.waitUntil(lambda: form.height() > before)
    label = form.card_label
    qtbot.waitUntil(lambda: label.height() >= label.heightForWidth(label.width()))


def test_the_payment_is_among_the_next_ones(bank, card, buy, show, open_form, settle) -> None:
    buy(card, 40_000)
    home = show(DashboardPage)
    button = home.upcoming_strip.date_buttons[0]
    assert "Pagar Visa" in button.accessibleName()
    button.click()
    form = open_form()
    assert (form.windowTitle(), form.amount_edit.text()) == ("Pagar tarjeta", "40.000")
    form.reject()

    # Nothing repeats, but the card still waits for its payment.
    page = show(RecurringPage)
    assert page.upcoming_table.isVisible()
    assert not page.table.isVisible()
    page.upcoming_table.selectRow(0)
    assert page.confirm_button.text() == "Pagar"
    assert not page.skip_button.isEnabled(), "A statement cannot be skipped."
    page.confirm_button.click()
    open_form().submit()
    settle()
    assert not page.upcoming_table.isVisible()
