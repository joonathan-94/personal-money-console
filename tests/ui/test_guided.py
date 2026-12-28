from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest
from PySide6.QtCore import Qt

from money_console.application import AccountInput, MovementInput
from money_console.config.settings import load_settings
from money_console.domain.enums import AccountType, CurrencyUnit, KakeiboGroup, MovementKind
from money_console.presentation.dashboard_page import DashboardPage
from money_console.presentation.matrix_effects import CAPTION_ROLE
from money_console.presentation.movements_page import MovementsPage

pytestmark = pytest.mark.ui


def _account(context) -> int:
    return context.services.accounts.create(
        AccountInput(
            "Efectivo", AccountType.CASH, CurrencyUnit.CLP, Decimal(1000), date(2026, 1, 1)
        )
    ).id


def test_menu_is_grouped_and_each_row_is_a_section(window) -> None:
    menu = window.navigation
    rows = [(menu.item(row).text(), menu.item(row).data(CAPTION_ROLE)) for row in range(12)]
    assert menu.count() == len(window.sections) == 12
    assert [title for title, _ in rows] == [section.title for section in window.sections]
    assert [(title, caption) for title, caption in rows if caption] == [
        ("Movimientos", "Día a día"),
        ("Presupuestos", "Planificación"),
        ("Reportes", "Análisis"),
        ("Categorías", "Configuración"),
    ]
    heights = [menu.visualItemRect(menu.item(row)).height() for row in range(3)]
    assert heights[1] > heights[0] == heights[2]


def test_first_steps(window, context, open_form, settle) -> None:
    home = window.page(DashboardPage)
    assert home.welcome.isVisible() and home.content.isHidden()
    home.welcome.buttons[0].click()
    form = open_form()
    form.type_box.set_value(AccountType.CASH)
    assert form.name_edit.text() == "Efectivo"
    form.name_edit.setText("Mi billetera")
    form.type_box.set_value(AccountType.SAVINGS)
    assert form.name_edit.text() == "Mi billetera"  # It never replaces what was written.
    form.name_edit.setText("")
    form.submit()
    settle()
    assert "obligatorio" in form.error_label.text()
    assert context.services.categories.list_all() == ()

    form.name_edit.setText("Mi billetera")
    form.currency_box.set_value(CurrencyUnit.USD)
    form.balance_edit.setText("120,50")
    form.submit()
    settle()
    settle()
    assert home.content.isVisible() and home.welcome.isHidden()
    assert str(context.services.accounts.list_all()[0].balance) == "USD 120,50"
    assert context.services.categories.list_all()
    assert context.settings.general.base_currency == "USD"
    stored = load_settings(context.paths, env_files=(), environ={})
    assert stored.general.base_currency == "USD"


@pytest.mark.parametrize(
    "title", ["Cuentas", "Categorías", "Etiquetas", "Presupuestos", "Metas", "Movimientos"]
)
def test_empty_sections_offer_how_to_begin(window, context, open_form, settle, title) -> None:
    if title == "Movimientos":
        _account(context)
        context.services.categories.apply_base_seed()
    window.open_section(title)
    settle()
    page = window.stack.currentWidget()
    assert page.empty_state.isVisible() and page.table.isHidden()
    button = next(b for b in page.empty_state.buttons if b.text().startswith("Nuev"))
    button.click()
    open_form().reject()


def test_empty_state_leaves_when_there_is_something(window, context, settle) -> None:
    window.open_section("Etiquetas")
    settle()
    page = window.stack.currentWidget()
    context.services.tags.create("viaje")
    page.reload()
    settle()
    assert page.table.isVisible() and page.empty_state.isHidden()


def test_filters_without_results_can_be_cleared(window, context, settle) -> None:
    context.services.movements.create(
        MovementInput(_account(context), MovementKind.INCOME, Decimal(1), date(2026, 1, 2))
    )
    window.open_section("Movimientos")
    settle()
    page = window.page(MovementsPage)
    assert page.table.isVisible()
    assert page.more_filters.isHidden() and not page.clear_button.isEnabled()
    page.more_button.click()
    assert page.more_filters.isVisible()
    page.kind_filter.set_value(MovementKind.EXPENSE)
    page.deleted_check.setChecked(True)
    page.more_button.click()
    settle()
    # Filters out of sight are still announced.
    assert page.more_button.text() == "Más filtros (2)"
    assert page.no_matches.isVisible() and page.empty_state.isHidden()
    page.no_matches.buttons[0].click()
    settle()
    assert page.table.isVisible() and page.no_matches.isHidden()
    assert page.more_button.text() == "Más filtros"


def test_save_and_add_another(window, context, open_form, settle) -> None:
    account = _account(context)
    food = context.services.categories.create("Comida", KakeiboGroup.SURVIVAL).id
    tag = context.services.tags.create("viaje")
    window.register(MovementKind.EXPENSE)
    form = open_form()
    form.another_button.click()
    assert "número" in form.error_label.text() or "monto" in form.error_label.text().lower()
    form.amount_edit.setText("1.000")
    form.category_box.set_value(food)
    assert "indispensable" in form.hint_label.text()
    form.description_edit.setText("Pan")
    form.date_edit.set_value(date(2026, 2, 3))
    form.tag_list.item(0).setCheckState(Qt.CheckState.Checked)
    form.another_button.click()
    settle()
    assert form.isVisible() and "Guardado" in form.error_label.text()
    assert (form.amount_edit.text(), form.description_edit.text()) == ("", "")
    assert form.category_box.value() is None
    assert form.selected_tag_ids() == frozenset()
    assert (form.account_box.value(), form.date_edit.value()) == (account, date(2026, 2, 3))
    assert len(window.page(MovementsPage).table.records) == 1
    assert window.page(MovementsPage).table.records[0].tags == (tag,)

    form.amount_edit.setText("500")
    form.category_box.set_value(food)
    form.submit()
    settle()
    assert not window.findChildren(type(form)) or not form.isVisible()
    assert len(context.services.movements.search().items) == 2


def test_editing_does_not_offer_another(window, context, open_form, settle) -> None:
    context.services.movements.create(
        MovementInput(_account(context), MovementKind.INCOME, Decimal(1), date(2026, 1, 2))
    )
    window.open_section("Movimientos")
    settle()
    window.page(MovementsPage).table.selectRow(0)
    window.page(MovementsPage).edit_button.click()
    assert not hasattr(open_form(), "another_button")
