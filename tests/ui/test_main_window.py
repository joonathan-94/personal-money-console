from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QGuiApplication

from money_console.application import AccountInput, AppServices, MovementInput
from money_console.config.settings import SettingsError, load_settings
from money_console.domain.enums import (
    AccountType,
    CurrencyUnit,
    KakeiboGroup,
    MovementDirection,
    MovementKind,
)
from money_console.infrastructure.rate_provider import FakeRateProvider
from money_console.presentation import app, movements_page, pages, rates_page
from money_console.presentation.movements_page import MovementsPage
from money_console.presentation.palettes import ThemeName

pytestmark = pytest.mark.ui


def _account(context, name="Efectivo", currency=CurrencyUnit.CLP):
    return context.services.accounts.create(
        AccountInput(name, AccountType.CASH, currency, Decimal(1000), date(2026, 1, 1))
    )


def _page(window, title):
    return window.page(next(section for section in window.sections if section.title == title))


def _expense(context):
    category = context.services.categories.create("Ocio", KakeiboGroup.OPTIONAL)
    return context.services.movements.create(
        MovementInput(
            _account(context).id,
            MovementKind.EXPENSE,
            Decimal(300),
            date(2026, 1, 2),
            "Cine",
            category.id,
        )
    )


def test_every_section_is_created_when_it_is_opened(window, settle) -> None:
    for row, section in enumerate(window.sections):
        assert window.stack.count() == row or row == 0
        window.navigation.setCurrentRow(row)
        settle()
        assert window.stack.currentWidget() is window.page(section)
    assert window.stack.count() == window.navigation.count()


@pytest.mark.parametrize("theme", [ThemeName.LIGHT, ThemeName.MATRIX])
def test_opening_a_section_never_resizes_the_window(window, settle, theme) -> None:
    if QGuiApplication.platformName() != "windows":
        pytest.skip("The sizes are for the fonts of Windows.")
    window.set_theme(theme)
    window.resize(1, 1)  # It stays as small as it can be.
    size = window.size()
    for section in window.sections:
        window.open_section(section.title)
        settle()
    assert window.size() == size


def test_credit_account_debt_is_stored_as_negative(window, context, open_form, settle) -> None:
    window.open_section("Cuentas")
    _page(window, "Cuentas").new_button.click()
    form = open_form()
    form.submit()
    settle()
    assert "obligatorio" in form.error_label.text()
    assert form.isVisible()

    form.name_edit.setText("Tarjeta")
    form.type_box.set_value(AccountType.CREDIT)
    form.balance_edit.setText("85.000")
    assert not form.nature_box.isEnabled()
    form.submit()
    settle()
    assert str(context.services.accounts.list_all()[0].balance) == "-$85.000"
    assert len(_page(window, "Cuentas").table.records) == 1

    _page(window, "Cuentas").table.selectRow(0)
    _page(window, "Cuentas").edit_button.click()
    form = open_form()
    assert form.balance_edit.text() == "85.000"
    form.submit()
    settle()
    assert str(context.services.accounts.list_all()[0].balance) == "-$85.000"


def test_deactivating_asks_first(window, context, settle, monkeypatch) -> None:
    context.services.tags.create("viaje")
    page = _page(window, "Etiquetas")
    window.open_section("Etiquetas")
    settle()
    page.table.selectRow(0)
    monkeypatch.setattr(pages, "confirm", lambda *_, **_options: False)
    page.toggle_button.click()
    settle()
    assert context.services.tags.list_all()[0].is_active

    monkeypatch.setattr(pages, "confirm", lambda *_, **_options: True)
    page.toggle_button.click()
    settle()
    assert page.table.records == ()
    page.inactive_check.setChecked(True)
    settle()
    page.table.selectRow(0)
    assert page.toggle_button.text() == "Reactivar"
    page.toggle_button.click()
    settle()
    assert context.services.tags.list_all()[0].is_active


def test_quick_expense(window, context, open_form, settle) -> None:
    _account(context, "Ahorro USD", CurrencyUnit.USD)
    pesos = _account(context, "Billetera")
    category = context.services.categories.create("Ocio", KakeiboGroup.OPTIONAL)
    tag = context.services.tags.create("amigos")

    window.register(MovementKind.EXPENSE)
    form = open_form()
    assert form.account_box.value() == pesos.id
    form.amount_edit.setText("1.500")
    form.submit()
    assert "categoría" in form.error_label.text()

    form.category_box.set_value(category.id)
    form.description_edit.setText("Café")
    form.tag_list.item(0).setCheckState(Qt.CheckState.Checked)
    form.submit()
    settle()
    movement = window.page(MovementsPage).table.records[0]
    assert (str(movement.amount), movement.description) == ("$1.500", "Café")
    assert movement.tags == (tag,)


def test_register_without_accounts_explains_what_is_missing(window, settle, monkeypatch) -> None:
    messages: list[str] = []
    monkeypatch.setattr(
        pages, "confirm", lambda *args, **_options: messages.append(args[2]) or True
    )
    window.register(MovementKind.INCOME)
    settle()
    assert "cuenta" in messages[0]
    # The answer takes to the section where it can be added.
    assert window.stack.currentWidget().title == "Cuentas"


def test_edit_adjustment_keeps_its_direction(window, context, open_form, settle) -> None:
    context.services.movements.create(
        MovementInput(
            _account(context).id,
            MovementKind.ADJUSTMENT,
            Decimal(50),
            date(2026, 1, 2),
            direction=MovementDirection.OUTFLOW,
        )
    )
    page = window.page(MovementsPage)
    page.reload()
    settle()
    page.table.selectRow(0)
    page.edit_button.click()
    form = open_form()
    form.amount_edit.setText("70")
    form.submit()
    settle()
    movement = context.services.movements.search().items[0]
    assert (movement.amount.amount, movement.direction) == (70, MovementDirection.OUTFLOW)


def test_delete_and_restore_movement(window, context, settle, monkeypatch) -> None:
    movement = _expense(context)
    monkeypatch.setattr(movements_page, "confirm", lambda *_, **_options: True)
    page = window.page(MovementsPage)
    page.reload()
    settle()
    page.table.selectRow(0)
    assert "Ocio (Opcional)" in page.detail_label.text()
    page.delete_button.click()
    settle()
    assert page.table.records == ()

    page.deleted_check.setChecked(True)
    settle()
    page.table.selectRow(0)
    assert page.delete_button.text() == "Restaurar"
    assert not page.edit_button.isEnabled()
    page.delete_button.click()
    settle()
    assert context.services.movements.get(movement.id).is_deleted is False


def test_filters(window, qtbot) -> None:
    page = window.page(MovementsPage)
    window.open_section(page.title)
    page.min_edit.setText("10.50")
    qtbot.waitUntil(page.filter_error.isVisible)
    page.min_edit.setText("1.000")
    page.from_check.setChecked(True)
    page.from_edit.set_value(date(2026, 1, 1))
    page.kind_filter.set_value(MovementKind.INCOME)
    criteria = page.current_filter()
    assert (criteria.min_amount, criteria.start_date, criteria.end_date, criteria.kind) == (
        Decimal(1000),
        date(2026, 1, 1),
        None,
        MovementKind.INCOME,
    )
    page.clear_filters()
    assert page.filter_error.isHidden()
    assert page.current_filter().min_amount is None


def test_pages_of_movements(window, context, settle) -> None:
    account = _account(context)
    for _ in range(movements_page.PAGE_SIZE + 1):
        context.services.movements.create(
            MovementInput(account.id, MovementKind.INCOME, Decimal(1), date(2026, 1, 2))
        )
    page = window.page(MovementsPage)
    page.reload()
    settle()
    assert page.total_label.text() == "1 a 100 de 101"
    page.next_button.click()
    settle()
    assert len(page.table.records) == 1
    assert not page.next_button.isEnabled()

    context.services.movements.delete(page.table.records[0].id)
    page.reload()
    settle()
    assert page.total_label.text() == "1 a 100 de 100"


def test_fetched_rate_is_saved_only_when_confirmed(
    window, context, open_form, settle, monkeypatch
) -> None:
    provider = FakeRateProvider({(CurrencyUnit.USD, date.today()): Decimal("950.5")})
    uow_factory = context.services.rates._uow_factory
    context.services = AppServices.build(uow_factory, provider)
    page = _page(window, "Tasas")
    window.open_section("Tasas")
    settle()
    for accepted in (False, True):
        monkeypatch.setattr(rates_page, "confirm", lambda *_, answer=accepted, **_options: answer)
        page.fetch_button.click()
        open_form().submit()
        settle()
        assert len(context.services.rates.list_all()) == int(accepted)
    assert "$950,50" in page.current_label.text()

    page.amount_edit.setText("10000")
    page.convert_button.click()
    settle()
    assert "USD 10,52" in page.result_label.text()


def test_failed_query_offers_manual_entry(window, context, open_form, settle) -> None:
    window.open_section("Tasas")
    _page(window, "Tasas").fetch_button.click()
    form = open_form()
    form.type_box.set_value(CurrencyUnit.UF)
    form.submit()
    settle()
    assert form.error_label.isVisible()
    manual = next(b for b in form.buttons.buttons() if b.text() == "Ingresar manualmente")
    manual.click()
    form = open_form()
    assert form.type_box.value() is CurrencyUnit.UF
    form.value_edit.setText("39.123,45")
    form.submit()
    settle()
    assert context.services.rates.list_all()[0].value_clp == Decimal("39123.45")


def test_settings_are_stored_and_applied(window, context, open_form, settle) -> None:
    account = _account(context)
    window.open_settings()
    form = open_form()
    form.threshold_spin.setValue(65)
    form.url_edit.setText("ftp://x")
    form.submit()
    assert form.error_label.isVisible()
    form.url_edit.setText("https://example.com/api")
    form.currency_box.set_value(CurrencyUnit.USD)
    form.account_box.set_value(account.id)
    form.submit()
    settle()
    assert context.settings.general.base_currency == "USD"
    assert context.settings.budgets.alert_threshold_percent == 65
    stored = load_settings(context.paths, env_files=(), environ={})
    assert stored.network.rate_provider_url == "https://example.com/api"
    assert stored.ui.default_account_id == account.id


def test_invalid_configuration_is_explained(qapp, monkeypatch) -> None:
    shown: list[str] = []
    monkeypatch.setattr(app.sys, "excepthook", app.sys.excepthook)
    monkeypatch.setattr(app.QMessageBox, "critical", lambda *args: shown.append(args[2]))

    def broken():
        raise SettingsError("config.toml dañado")

    assert app.run_app(bootstrap_fn=broken, argv=[]) == 1
    assert shown == ["config.toml dañado"]
