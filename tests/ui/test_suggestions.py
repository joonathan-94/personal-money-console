"""What the form of a movement fills in, and what it asks before saving."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace
from datetime import date, timedelta
from decimal import Decimal

import pytest
from PySide6.QtCore import QEvent, QPoint, Qt
from PySide6.QtGui import QFocusEvent, QKeyEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QWidget

from money_console.application import AccountInput, MovementInput, RecurringInput
from money_console.config.settings import load_settings
from money_console.domain.enums import (
    AccountType,
    CurrencyUnit,
    Frequency,
    KakeiboGroup,
    MovementKind,
    RecurringKind,
)
from money_console.presentation.main_window import MainWindow
from money_console.presentation.movement_dialog import MovementDialog
from money_console.presentation.movements_page import MovementsPage
from money_console.presentation.recurring_page import RecurringPage
from money_console.presentation.widgets import ChoiceBox, FormDialog

pytestmark = pytest.mark.ui

TODAY = date.today()
Key = Qt.Key


@pytest.fixture
def ids(context) -> dict[str, int]:
    services = context.services
    accounts = {
        name: services.accounts.create(
            AccountInput(name, kind, currency, Decimal(0), date(2020, 1, 1))
        ).id
        for name, kind, currency in (
            ("Banco", AccountType.CHECKING, CurrencyUnit.CLP),
            ("Efectivo", AccountType.CASH, CurrencyUnit.CLP),
            ("Dólares", AccountType.SAVINGS, CurrencyUnit.USD),
        )
    }
    categories = {
        name: services.categories.create(name, KakeiboGroup.OPTIONAL).id
        for name in ("Cafetería", "Comida")
    }
    return accounts | categories


@pytest.fixture
def coffee(context, ids) -> MovementInput:
    """Something bought every week, always at the same price."""
    data = MovementInput(
        account_id=ids["Efectivo"],
        kind=MovementKind.EXPENSE,
        amount=Decimal(2500),
        occurred_on=TODAY,
        description="Café",
        category_id=ids["Cafetería"],
    )
    for weeks in range(1, 7):
        day = TODAY - timedelta(weeks=weeks)
        context.services.movements.create(replace(data, occurred_on=day))
    return data


@pytest.fixture
def new_expense(window, open_form) -> Callable[[], MovementDialog]:
    def open_it() -> MovementDialog:
        window.register(MovementKind.EXPENSE)
        return open_form()

    return open_it


def _type(field: QWidget, text: str) -> None:
    """Send the letters one by one; QTest closes the program with the ones that have accents."""
    for char in text:
        for kind in (QEvent.Type.KeyPress, QEvent.Type.KeyRelease):
            event = QKeyEvent(kind, 0, Qt.KeyboardModifier.NoModifier, char)
            QApplication.sendEvent(field, event)


def _leave(field: QWidget) -> None:
    """Press Tab. An open list receives the keys, as in the real screen."""
    popup = getattr(field, "popup", None)
    QTest.keyClick(popup if popup is not None and popup.isVisible() else field, Key.Key_Tab)
    # Only the active window tells its fields that they lost the focus.
    reason = Qt.FocusReason.TabFocusReason
    QApplication.sendEvent(field, QFocusEvent(QEvent.Type.FocusOut, reason))


def _choose(box: ChoiceBox, value: int) -> None:
    box.set_value(value)
    box.activated.emit(box.currentIndex())


def _shown(form: MovementDialog) -> tuple[str, str, str]:
    return (
        form.amount_edit.text(),
        form.category_box.currentText().split(" · ")[0],
        form.account_box.currentText().split(" (")[0],
    )


def _proposed(form: MovementDialog) -> list[str]:
    fields = ("amount_edit", "category_box", "account_box")
    return [name for name in fields if getattr(form, name).property("proposed")]


def _offered(form: MovementDialog) -> list[str]:
    popup = form.description_edit.popup
    if not popup.isVisible():
        return []
    return [popup.model().index(row, 0).data() for row in range(popup.model().rowCount())]


def _is_closed(window: MainWindow) -> bool:
    return not any(form.isVisible() for form in window.findChildren(FormDialog))


def _stored(context) -> int:
    return context.services.movements.search().total


EMPTY = ("", "Selecciona una categoría", "Banco")
COFFEE = ("2.500", "Cafetería", "Efectivo")


def test_choosing_a_suggestion_fills_in_the_rest(coffee, new_expense, qtbot) -> None:
    form = new_expense()
    edit = form.description_edit
    _type(edit, "CAF")
    assert _offered(form) == ["Café"]
    QTest.keyClick(edit.popup, Key.Key_Down)
    QTest.keyClick(edit.popup, Key.Key_Return)
    assert edit.text() == "Café" and not edit.popup.isVisible()
    assert _shown(form) == COFFEE
    assert _proposed(form) == ["amount_edit", "category_box", "account_box"]
    label = form.proposal_label.text()
    assert label == "Completado con tu historial: categoría, cuenta y monto."
    # The amount is ready to be typed over, and nothing was saved yet.
    assert form.focusWidget() is form.amount_edit
    assert form.amount_edit.selectedText() == "2.500"


def test_a_suggestion_can_be_clicked(coffee, new_expense) -> None:
    form = new_expense()
    _type(form.description_edit, "ca")
    popup = form.description_edit.popup
    place = popup.visualRect(popup.model().index(0, 0)).center()
    QTest.mouseClick(popup.viewport(), Qt.MouseButton.LeftButton, pos=place)
    assert form.description_edit.text() == "Café" and _shown(form) == COFFEE


def test_the_down_key_offers_the_most_usual_without_choosing_any(coffee, new_expense) -> None:
    form = new_expense()
    edit = form.description_edit
    QTest.keyClick(edit, Key.Key_Down)
    assert _offered(form) == ["Café"] and edit.text() == ""
    QTest.keyClick(edit.popup, Key.Key_Escape)
    assert not edit.popup.isVisible() and form.isVisible()
    assert _shown(form) == EMPTY


def test_what_is_typed_is_never_replaced_by_a_suggestion(context, coffee, new_expense) -> None:
    longer = replace(coffee, description="Café con torta", amount=Decimal(6000))
    context.services.movements.create(longer)
    form = new_expense()
    edit = form.description_edit
    _type(edit, "Café")
    assert _offered(form) == ["Café con torta"]
    QTest.keyClick(edit.popup, Key.Key_Return)  # Nothing was chosen in the list.
    assert edit.text() == "Café" and not edit.popup.isVisible()
    assert _shown(form) == COFFEE and form.focusWidget() is form.amount_edit


def test_leaving_the_description_fills_in_the_rest(coffee, new_expense) -> None:
    form = new_expense()
    _type(form.description_edit, "cafe")
    assert _shown(form) == EMPTY  # Not while typing: every letter would change the form.
    _leave(form.description_edit)
    assert not form.description_edit.popup.isVisible()
    assert form.focusWidget() is form.amount_edit
    assert _shown(form) == COFFEE


def test_enter_never_saves_what_nobody_has_seen(
    window, coffee, new_expense, context, settle
) -> None:
    before = _stored(context)
    form = new_expense()
    form.description_edit.setText("Café")
    QTest.keyClick(form.description_edit, Key.Key_Return)
    settle()
    assert _stored(context) == before and form.focusWidget() is form.amount_edit
    assert _shown(form) == COFFEE
    QTest.keyClick(form.amount_edit, Key.Key_Return)
    settle()
    assert _stored(context) == before + 1 and _is_closed(window)


def test_what_the_user_decides_stays(coffee, new_expense, ids) -> None:
    form = new_expense()
    _type(form.amount_edit, "9000")
    _leave(form.amount_edit)
    _choose(form.category_box, ids["Comida"])
    _type(form.description_edit, "café")
    _leave(form.description_edit)
    assert _shown(form) == ("9.000", "Comida", "Efectivo")
    assert _proposed(form) == ["account_box"]
    assert "La última vez: $2.500, el " in form.proposal_label.text()


def test_another_description_takes_back_the_proposal(coffee, new_expense) -> None:
    form = new_expense()
    edit = form.description_edit
    for text, shown in (("café", COFFEE), ("zapatos", EMPTY), ("café", COFFEE), ("", EMPTY)):
        edit.selectAll()
        QTest.keyClick(edit, Key.Key_Delete)
        _type(edit, text)
        _leave(edit)
        assert _shown(form) == shown, text
        assert bool(_proposed(form)) is (shown is COFFEE)


def test_a_new_description_takes_the_category_of_similar_ones(coffee, new_expense) -> None:
    form = new_expense()
    _type(form.description_edit, "Café helado")
    _leave(form.description_edit)
    assert _shown(form) == ("", "Cafetería", "Banco") and _proposed(form) == ["category_box"]


def test_an_amount_in_another_currency_is_not_proposed(coffee, new_expense, ids) -> None:
    form = new_expense()
    form.description_edit.setText("Café")
    form.description_edit.decided.emit()
    assert _shown(form) == COFFEE
    _choose(form.account_box, ids["Dólares"])
    assert _shown(form) == ("", "Cafetería", "Dólares")
    assert "monto" not in form.proposal_label.text()
    _choose(form.account_box, ids["Efectivo"])
    assert _shown(form) == COFFEE


def test_adding_another_keeps_the_account_and_forgets_the_rest(
    context, coffee, new_expense, settle, ids
) -> None:
    form = new_expense()
    form.description_edit.setText("Café")
    form.description_edit.decided.emit()
    form.another_button.click()
    settle()
    assert "Guardado" in form.error_label.text()
    assert _shown(form) == ("", "Selecciona una categoría", "Efectivo")
    assert _proposed(form) == [] and form.focusWidget() is form.description_edit
    _type(form.description_edit, "Zapatos")
    _leave(form.description_edit)
    assert form.account_box.value() == ids["Efectivo"]


def test_editing_offers_descriptions_but_changes_nothing_else(
    window, context, coffee, ids, settle, open_form
) -> None:
    context.services.movements.create(
        replace(coffee, description="Pan", amount=Decimal(900), account_id=ids["Banco"])
    )
    window.open_section("Movimientos")
    settle()
    page = window.page(MovementsPage)
    page.table.selectRow(
        next(i for i, m in enumerate(page.table.records) if m.amount.amount == 900)
    )
    page.edit_button.click()
    form = open_form()
    assert not form.proposal_label.isVisible()
    form.description_edit.selectAll()
    _type(form.description_edit, "caf")
    assert _offered(form) == ["Café"]
    QTest.keyClick(form.description_edit.popup, Key.Key_Down)
    QTest.keyClick(form.description_edit.popup, Key.Key_Return)
    assert form.description_edit.text() == "Café"
    assert _shown(form) == ("900", "Cafetería", "Banco")


def test_without_history_the_form_says_how_it_will_help(new_expense, ids) -> None:
    form = new_expense()
    assert form.proposal_label.text().startswith("Cuando la repitas")
    QTest.keyClick(form.description_edit, Key.Key_Down)
    assert not form.description_edit.popup.isVisible()


def test_a_long_description_and_category_fit_in_the_list(context, coffee, new_expense) -> None:
    long_name = context.services.categories.create("Categoría " * 7, KakeiboGroup.EXTRA).id
    context.services.movements.create(
        replace(coffee, description="Café " + "muy largo " * 12, category_id=long_name)
    )
    form = new_expense()
    _type(form.description_edit, "caf")
    popup = form.description_edit.popup
    assert popup.width() <= form.description_edit.width()
    bottom = popup.visualRect(popup.model().index(1, 0)).bottom()
    assert bottom <= popup.viewport().height()
    assert not popup.grab().isNull()


# Doubts


def test_a_possible_mistake_is_asked_about_before_saving(
    window, coffee, new_expense, context, settle, qtbot
) -> None:
    before = _stored(context)
    form = new_expense()
    form.description_edit.setText("Café")
    form.description_edit.decided.emit()
    _type(form.amount_edit, "25000")
    form.accept_button.click()
    settle()
    assert "$25.000 es mucho más de lo habitual en «Café»" in form.error_label.text()
    assert form.isVisible() and _stored(context) == before
    assert form.accept_button.text() == "Guardar igual"
    # The second click of a double one must not answer the question.
    assert not form.accept_button.isEnabled()
    qtbot.waitUntil(form.accept_button.isEnabled)
    form.accept_button.click()
    settle()
    assert _stored(context) == before + 1 and _is_closed(window)


def test_changing_something_asks_again(coffee, new_expense, context, settle, qtbot) -> None:
    context.services.movements.create(coffee)
    before = _stored(context)
    form = new_expense()
    form.description_edit.setText("Café")
    form.description_edit.decided.emit()
    form.submit()
    settle()
    assert "Ya registraste «Café»" in form.error_label.text()
    _type(form.amount_edit, "25001")
    assert form.accept_button.text() == "Guardar" and form.error_label.isHidden()
    form.submit()
    settle()
    assert "mucho más de lo habitual" in form.error_label.text()
    assert _stored(context) == before


def test_accepting_also_works_when_adding_another(
    coffee, new_expense, context, settle, qtbot
) -> None:
    context.services.movements.create(coffee)
    form = new_expense()
    for _ in range(2):  # The second one is asked about again.
        form.description_edit.setText("Café")
        form.description_edit.decided.emit()
        form.amount_edit.setText("30.000")
        form.another_button.click()
        settle()
        assert form.accept_button.text() == "Guardar igual"
        qtbot.waitUntil(form.another_button.isEnabled)
        form.another_button.click()
        settle()
        assert "Guardado" in form.error_label.text()
        assert form.accept_button.text() == "Guardar"


def test_confirming_a_recurring_date_also_asks(
    window, context, ids, settle, open_form, qtbot
) -> None:
    services = context.services
    services.recurring.create(
        RecurringInput(
            "Arriendo",
            RecurringKind.EXPENSE,
            Decimal(450_000),
            ids["Banco"],
            Frequency.MONTHLY,
            TODAY,
            category_id=ids["Comida"],
        )
    )
    services.movements.create(
        MovementInput(
            ids["Banco"], MovementKind.EXPENSE, Decimal(450_000), TODAY, "Arriendo", ids["Comida"]
        )
    )
    window.open_section("Recurrentes")
    settle()
    page = window.page(RecurringPage)
    page.upcoming_table.selectRow(0)
    page.confirm_button.click()
    form = open_form()
    form.submit()
    settle()
    assert "Ya registraste «Arriendo»" in form.error_label.text()
    assert form.accept_button.text() == "Registrar igual" and _stored(context) == 1
    qtbot.waitUntil(form.accept_button.isEnabled)
    form.submit()
    settle()
    assert _stored(context) == 2


def test_suggestions_can_be_turned_off(
    window, context, coffee, new_expense, open_form, settle
) -> None:
    context.services.movements.create(coffee)
    before = _stored(context)
    window.open_settings()
    settings = open_form()
    assert settings.suggestions_check.isChecked()
    settings.suggestions_check.setChecked(False)
    settings.submit()
    settle()
    assert not load_settings(context.paths, env_files=(), environ={}).ui.suggestions
    form = new_expense()
    assert not form.proposal_label.isVisible()
    _type(form.description_edit, "Café")
    assert _offered(form) == []
    _leave(form.description_edit)
    assert _shown(form) == EMPTY
    _type(form.amount_edit, "2500")
    form.category_box.setCurrentIndex(1)
    form.account_box.setCurrentIndex(1)
    form.submit()
    settle()
    assert _stored(context) == before + 1


def test_the_list_opens_under_the_field(coffee, new_expense) -> None:
    form = new_expense()
    _type(form.description_edit, "c")
    edit, popup = form.description_edit, form.description_edit.popup
    below = edit.mapToGlobal(QPoint(0, edit.height()))
    assert abs(popup.x() - below.x()) <= 2 and popup.width() == edit.width()


def test_leaving_the_amount_does_not_ask_twice(coffee, new_expense, settle, qtbot) -> None:
    form = new_expense()
    form.description_edit.setText("Café")
    form.description_edit.decided.emit()
    _type(form.amount_edit, "25000")
    form.accept_button.click()
    settle()
    assert form.accept_button.text() == "Guardar igual"
    form.amount_edit.editingFinished.emit()  # The field writes «25.000»: the same amount.
    assert form.amount_edit.text() == "25.000"
    assert form.is_confirmed and form.accept_button.text() == "Guardar igual"
