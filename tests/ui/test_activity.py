"""The window with everything that was done, and the ways that lead to it and out of it."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace
from datetime import date, datetime, time, timedelta
from decimal import Decimal

import pytest
from PySide6.QtWidgets import QPushButton
from shiboken6 import isValid

from money_console.application import AccountInput, MovementInput, TransferInput
from money_console.application.activity_service import ActivityService
from money_console.application.dto import MovementPage
from money_console.application.errors import DatabaseUnavailableError
from money_console.application.ports import ActivityRecord, FieldChange
from money_console.application.ports.user_store import AccessEvent
from money_console.domain.enums import (
    AccountType,
    AllocationDirection,
    AuditAction,
    BudgetStatus,
    CurrencyUnit,
    Frequency,
    GoalStatus,
    KakeiboGroup,
    MovementDirection,
    MovementKind,
    RecurringKind,
    ResolutionStatus,
)
from money_console.domain.user import Role, User
from money_console.infrastructure.audit import AUDITED, TRACKED_FIELDS
from money_console.presentation import activity_dialog as dialog_module
from money_console.presentation import activity_text as texts
from money_console.presentation.activity_dialog import ActivityDialog
from money_console.presentation.activity_text import (
    describe_changes,
    describe_record,
    list_details,
)
from money_console.presentation.formatting import format_date
from money_console.presentation.movements_page import MovementsPage
from money_console.presentation.pages import AccountsPage, TagsPage
from money_console.presentation.users_page import UsersPage
from money_console.presentation.widgets import RecordTable

pytestmark = pytest.mark.ui

NOON = datetime.combine(date.today(), time(12)).astimezone()
EDIT = {
    "note": (None, "Pan"),
    "description": "Feria",
    "kind": "EXPENSE",
    "amount": ("$10.000", "$12.500"),
    "account_id": "Banco",
    "category_id": "Comida",
    "occurred_on": "2026-12-05",
}


def _fields(values: dict[str, object]) -> tuple[FieldChange, ...]:
    """A pair is what was said before and after. A text did not change."""
    return tuple(
        FieldChange(field, *(value if isinstance(value, tuple) else (value, value)))
        for field, value in values.items()
    )


def _event(number: int = 1, values: dict[str, object] = EDIT, **data: object) -> ActivityRecord:
    event = ActivityRecord(number, NOON, "Movement", 7, AuditAction.UPDATE, _fields(values))
    return replace(event, **data)


def _texts(table: RecordTable, row: int = 0) -> list[str]:
    model = table.model()
    return [model.index(row, column).data() for column in range(model.columnCount())]


@pytest.fixture
def events(context) -> list[ActivityRecord]:
    with context.services.activity._uow_factory() as uow:
        return uow.activity.records


@pytest.fixture
def opened(window, settle) -> Callable[[], ActivityDialog]:
    def find() -> ActivityDialog:
        settle()
        return next(d for d in window.findChildren(ActivityDialog) if d.isVisible())

    return find


@pytest.fixture
def bank(context) -> int:
    start = date(2020, 1, 1)
    data = AccountInput("Banco", AccountType.CHECKING, CurrencyUnit.CLP, Decimal(0), start)
    return context.services.accounts.create(data).id


def test_every_stored_name_has_a_text_in_spanish() -> None:
    assert set(texts.FIELDS) == set(TRACKED_FIELDS)
    assert set(texts.RECORD_LABELS) == {*AUDITED, "Backup"}
    assert {kind for kinds in texts.TYPE_FILTERS for kind in kinds} == set(texts.RECORD_LABELS)
    # Each action is behind one of the buttons.
    assert sorted(a for actions in texts.ACTION_FILTERS for a in actions) == sorted(AuditAction)
    assert set(texts.ACTION_LABELS) == set(AuditAction)
    words = (
        *(AccountType, AllocationDirection, BudgetStatus, Frequency, GoalStatus, KakeiboGroup),
        *(MovementDirection, MovementKind, RecurringKind, ResolutionStatus),
    )
    assert not {word.value for kind in words for word in kind} - set(texts._WORDS)


def test_a_change_is_told_as_the_user_would() -> None:
    edit = _event()
    assert describe_record(edit) == "Gasto · Feria · $12.500 · 05-12-2026"
    assert describe_changes(edit) == "Monto: $10.000 → $12.500 · Nota: vacío → Pan"
    # What changed goes first; the rest is there to recognize the record.
    assert [detail[1:] for detail in list_details(edit)] == [
        ("Monto", "$10.000", "$12.500", False),
        ("Nota", "—", "Pan", False),
        ("Descripción", "Feria", "Sin cambios", True),
        ("Tipo", "Gasto", "Sin cambios", True),
        ("Categoría", "Comida", "Sin cambios", True),
        ("Cuenta", "Banco", "Sin cambios", True),
        ("Fecha", "05-12-2026", "Sin cambios", True),
    ]
    ended = _event(values={"name": "Arriendo", "ends_on": ("2026-12-05", None)})
    assert describe_changes(ended) == "Hasta: 05-12-2026 (se quitó)"
    disabled = _event(values={"name": "Alcancía", "is_active": ("True", "False")})
    assert describe_changes(disabled) == "En uso: Sí → No"


def test_what_is_created_or_deleted_says_when_and_where_it_was() -> None:
    values = {
        "description": "Feria",
        "amount": "$900",
        "account_id": "Banco",
        "category_id": "Comida",
        "occurred_on": "2026-12-05",
    }
    created = _event(
        values={field: (None, value) for field, value in values.items()}, action=AuditAction.CREATE
    )
    deleted = _event(values=values, action=AuditAction.SOFT_DELETE)
    gone = _event(
        values={field: (value, None) for field, value in values.items()}, action=AuditAction.DELETE
    )
    for event in (created, deleted, gone):
        assert describe_changes(event) == "05-12-2026 · Banco · Comida"
        assert texts.name_of(event) == "Feria" and texts.amount_of(event) == "$900"
    assert list_details(created)[1] == ("amount", "Monto", "—", "$900", False)
    assert list_details(deleted)[1] == ("amount", "Monto", "$900", "—", False)
    assert list_details(gone) == list_details(deleted)
    # The name is not repeated, and a plan says of which month it is.
    nameless = _event(values={"category_id": "Comida", "occurred_on": "2026-12-05"})
    assert describe_changes(nameless) == "05-12-2026"
    plan = _event(
        values={"period": (None, "2026-12"), "expected_income": (None, "$900")},
        entity_type="MonthlyPlan",
        action=AuditAction.CREATE,
    )
    assert (texts.kind_of(plan), describe_changes(plan)) == ("Plan del mes", "diciembre de 2026")


def test_the_other_records_are_told_too() -> None:
    transfer = _event(
        values={"from_account_id": "Banco", "to_account_id": "Ahorro", "source_amount": "$900"},
        entity_type="Transfer",
    )
    assert describe_record(transfer) == "Transferencia · Banco → Ahorro · $900"
    rate = _event(
        values={"rate_type": "UF", "value_clp": "38000,55", "effective_date": "2026-12-05"},
        entity_type="ExchangeRate",
    )
    assert describe_record(rate) == "Tasa · UF · $38.000,55 · 05-12-2026"
    # What the user writes in a review is private: only that it changed is known.
    review = replace(
        _event(entity_type="KakeiboReview"),
        fields=(FieldChange("summary", None, None, is_private=True),),
    )
    assert describe_changes(review) == "Resumen del mes: cambió"
    assert list_details(review)[0][1:] == ("Resumen del mes", "No se guarda", "Cambió", False)
    # Another version may write what this one does not know.
    unknown = _event(values={"colour": ("red", "blue"), "occurred_on": "someday"}, entity_type="X")
    assert describe_changes(unknown) == "colour: red → blue"
    assert describe_record(unknown) == "X · someday"


@pytest.mark.parametrize(
    ("days", "text"),
    [(0, "Hoy 12:00"), (1, "Ayer 12:00"), (2, f"{format_date(date.today() - timedelta(2))} 12:00")],
)
def test_recent_days_are_called_by_their_name(days, text) -> None:
    moment = datetime.combine(date.today() - timedelta(days=days), time(12)).astimezone()
    assert texts.format_moment(moment) == text


def test_the_details_of_the_first_event_are_in_sight(window, events, opened) -> None:
    events[:] = [_event(1), _event(2, entity_type="Tag", is_from_now=True)]
    window.open_history()
    dialog = opened()
    assert _texts(dialog.table)[1:] == [
        "Modificado",
        "Gasto · Feria",
        "$12.500",
        "Monto: $10.000 → $12.500 · Nota: vacío → Pan",
    ]
    assert dialog.name_label.text() == "Gasto · Feria · $12.500 · 05-12-2026"
    assert dialog.moment_label.text() == "Modificado · Hoy 12:00"
    assert _texts(dialog.detail_table) == ["Monto", "$10.000", "$12.500"]
    assert dialog.go_button.isVisible() and not dialog.old_label.isVisible()
    # What is completed with the present is said, and only movements are in Movimientos.
    dialog.table.selectRow(1)
    assert dialog.old_label.isVisible() and not dialog.go_button.isVisible()
    assert dialog.tabs.tabBar().isHidden(), "Without users there are no sign-ins."


def test_the_history_is_filtered(qtbot, window, events, opened, settle) -> None:
    last_month = NOON - timedelta(days=40)
    events[:] = [
        _event(1),
        _event(2, action=AuditAction.SOFT_DELETE),
        _event(3, {"name": (None, "viaje")}, entity_type="Tag", action=AuditAction.CREATE),
        _event(4, {"name": ("Vista", "Banco")}, entity_type="Account", occurred_at=last_month),
    ]
    window.open_history()
    dialog = opened()

    def shown() -> list[int]:
        settle()
        return [event.id for event in dialog.table.records]

    def counts() -> list[str]:
        return [button.text() for button in dialog.action_buttons._group.buttons()]

    everything = ["Todo (4)", "Creado (1)", "Modificado (2)", "Eliminado (1)"]
    assert shown() == [1, 2, 3, 4] and counts() == everything
    assert dialog.page_label.text() == "1 a 4 de 4"
    dialog.action_buttons.set_value(texts.DELETIONS)
    assert shown() == [2] and dialog.page_label.text() == "1 a 1 de 1"
    assert counts() == everything, "The buttons still say what the others would show."
    dialog.action_buttons.set_value(())
    dialog.type_box.set_value(("Account",))
    assert shown() == [4]
    dialog.period_box.set_value(30)
    assert not shown() and not dialog.page_label.text() and not dialog.name_label.text()
    assert not dialog.only_button.isEnabled() and not dialog.go_button.isVisible()
    dialog.type_box.set_value(())
    assert shown() == [1, 2, 3]
    dialog.text_edit.setText("viaje")
    qtbot.waitUntil(lambda: shown() == [3])
    assert counts() == ["Todo (1)", "Creado (1)", "Modificado (0)", "Eliminado (0)"]


def test_periods_start_at_midnight_and_include_today() -> None:
    midnight = datetime.combine(date.today(), time()).astimezone()
    assert dialog_module._start_of(None) is None
    assert dialog_module._start_of(1) == midnight
    week = dialog_module._start_of(7).astimezone().date()
    assert week == date.today() - timedelta(days=6)


def test_the_history_goes_page_by_page(window, events, opened, settle, monkeypatch) -> None:
    monkeypatch.setattr("money_console.application.activity_service.ACTIVITY_PAGE", 2)
    monkeypatch.setattr(dialog_module, "ACTIVITY_PAGE", 2)
    events[:] = [_event(number) for number in (1, 2, 3)]
    window.open_history()
    dialog = opened()
    assert dialog.next_button.isEnabled() and not dialog.previous_button.isEnabled()
    assert dialog.page_label.text() == "1 a 2 de 3"
    dialog.next_button.click()
    settle()
    assert [event.id for event in dialog.table.records] == [3]
    assert dialog.page_label.text() == "3 a 3 de 3"
    assert not dialog.next_button.isEnabled()
    dialog.previous_button.click()
    settle()
    assert len(dialog.table.records) == 2
    # A filter starts from the first page.
    dialog.next_button.click()
    settle()
    dialog.type_box.set_value(texts.MOVEMENT_TYPES)
    settle()
    assert dialog.page_label.text() == "1 a 2 de 3"


def test_one_record_can_be_followed(window, events, opened, settle) -> None:
    events[:] = [_event(1), _event(2, entity_id=8), _event(3, action=AuditAction.CREATE)]
    window.open_history(texts.MOVEMENT_TYPES)
    dialog = opened()
    dialog.table.selectRow(2)
    dialog.only_button.click()
    settle()
    assert [event.id for event in dialog.table.records] == [1, 3]
    assert dialog.table.selected().id == 3 and dialog.filters.isHidden()
    assert dialog.page_label.text() == "1 a 2 de 2"
    assert dialog.only_button.text() == "Ver todos los registros"
    dialog.only_button.click()
    settle()
    assert len(dialog.table.records) == 3 and dialog.filters.isVisible()
    assert dialog.type_box.value() == texts.MOVEMENT_TYPES, "The filters are as they were."
    assert dialog.only_button.text() == "Solo este registro"


def test_a_row_opens_its_own_history(window, context, events, opened, settle) -> None:
    tag = context.services.tags.create("viaje")
    window.open_section(TagsPage.title)
    settle()
    table = window.page(TagsPage).table
    table.select(tag.id)
    events[:] = [
        _event(1, {"name": "viaje"}, entity_type="Tag", entity_id=tag.id),
        _event(2, {"name": "otra"}, entity_type="Tag", entity_id=tag.id + 1),
    ]
    action = next(a for a in table.build_menu().actions() if a.text() == "Ver historial")
    action.trigger()
    dialog = opened()
    assert [event.id for event in dialog.table.records] == [1]
    assert dialog.name_label.text() == "Etiqueta · viaje" and dialog.filters.isHidden()
    dialog.only_button.click()
    settle()
    assert len(dialog.table.records) == 2


def test_every_section_opens_its_part_of_the_history(window, opened, settle) -> None:
    for section in window.sections:
        window.open_section(section.title)
        settle()
        page = window.page(section)
        named = [b for b in page.findChildren(QPushButton) if b.text() == "Historial"]
        assert named == [page.history_button], section.title
        page.history_button.click()
        dialog = opened()
        shown = dialog.type_box.value()
        assert shown == section.history_types, section.title
        assert shown or section.title in ("Inicio", "Reportes"), section.title
        dialog.reject()
        settle()


def test_the_event_of_a_movement_leads_to_it(window, context, bank, events, opened, settle) -> None:
    services = context.services
    data = MovementInput(bank, MovementKind.INCOME, Decimal(900), date(2026, 3, 1), "Sueldo")
    services.movements.create(data)
    wanted = services.movements.create(replace(data, occurred_on=date(2026, 3, 9)))
    services.movements.delete(wanted.id)
    events[:] = [_event(entity_id=wanted.id)]
    window.open_section(MovementsPage.title)
    settle()
    page = window.page(MovementsPage)
    page.text_edit.setText("otra cosa")
    window.open_section(AccountsPage.title)
    window.open_history()
    dialog = opened()
    dialog.go_button.click()
    settle()
    assert not isValid(dialog) and window.stack.currentWidget() is page
    assert page.table.selected().id == wanted.id
    # Only its day is shown, with what was deleted because it is.
    assert not page.text_edit.text() and page.deleted_check.isChecked()
    assert page.from_check.isChecked() and page.to_check.isChecked()
    assert page.from_edit.value() == page.to_edit.value() == date(2026, 3, 9)
    # The next time that the list is read, the choice is of the user.
    page.table.clearSelection()
    page.reload()
    settle()
    assert page.table.selected() is None


def test_the_event_of_a_transfer_leads_to_it_and_not_to_its_fee(
    window, context, bank, events, opened, settle, monkeypatch
) -> None:
    services = context.services
    cash = services.accounts.create(
        AccountInput("Caja", AccountType.CASH, CurrencyUnit.CLP, Decimal(0), date(2020, 1, 1))
    ).id
    transfer = services.transfers.create(TransferInput(bank, cash, Decimal(5), date(2026, 3, 9)))
    movement = services.movements.create(
        MovementInput(bank, MovementKind.INCOME, Decimal(900), date(2026, 3, 9))
    )
    fee = replace(movement, id=50, transfer_id=transfer.id, is_transfer_fee=True)
    sent = replace(fee, id=51, is_transfer_fee=False)
    rows, search = (movement, fee, sent), services.movements.search
    events[:] = [_event(entity_type="Transfer", entity_id=transfer.id)]
    window.open_history()
    dialog = opened()
    page = window.page(MovementsPage)
    monkeypatch.setattr(
        services.movements,
        "search",
        lambda *args, **page: MovementPage(rows, 3, search(*args, **page).catalog),
    )
    dialog.go_button.click()
    settle()
    assert page.table.selected().id == sent.id and not page.deleted_check.isChecked()


def test_readings_that_fail_together_are_told_once(window, opened, settle, monkeypatch) -> None:
    window.open_history()
    dialog = opened()
    told = []

    def fail(*_args: object, **_options: object) -> None:
        raise DatabaseUnavailableError("PostgreSQL no responde.")

    def tell(_parent: object, exc: Exception) -> None:
        told.append(str(exc))
        settle()  # The rest of the failures arrive while the message is open.

    for reading in ("list_page", "count_by_action"):
        monkeypatch.setattr(ActivityService, reading, fail)
    monkeypatch.setattr(dialog_module, "show_failure", tell)
    dialog.reload()
    settle()
    assert told == ["PostgreSQL no responde."]
    dialog.reload()
    settle()
    assert len(told) == 2, "Another attempt has its own message."


class _Accesses:
    def __init__(self) -> None:
        self.asked: list[str] = []

    def recent_access(self, *names: str) -> list[AccessEvent]:
        self.asked += names or ["everyone"]
        return [AccessEvent(2, NOON, None, "LOGIN_FAILED"), AccessEvent(1, NOON, "ana", "LOGIN")]


@pytest.mark.parametrize("is_admin", [True, False])
def test_accesses_are_of_everyone_only_for_an_administrator(
    window, context, opened, is_admin
) -> None:
    context.user = User(1, "ana", Role.ADMIN if is_admin else Role.USER, "public")
    source = _Accesses()
    window._auth, window._admin = source, source if is_admin else None
    window.open_history(UsersPage.history_types if is_admin else ())
    dialog = opened()
    assert source.asked == (["everyone"] if is_admin else ["ana"])
    shown = _texts(dialog.access_table)
    assert len(shown) == (3 if is_admin else 2) and shown[-1] == "Intento fallido de entrar"
    # The section of the users opens it by the accesses.
    assert dialog.access_table.isVisible() is is_admin
    if is_admin:
        assert shown[1] == "Nombre desconocido"
    window._auth = window._admin = None
