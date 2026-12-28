from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal

import pytest

from money_console.application.ports import ActivityRecord, ActivitySubject, FieldChange
from money_console.application.ports.user_store import AccessEvent
from money_console.domain.enums import AuditAction, CurrencyUnit, MovementKind
from money_console.domain.money import Money
from money_console.domain.user import Role, User
from money_console.infrastructure.activity_repository import _SUBJECTS
from money_console.infrastructure.audit import TRACKED_FIELDS
from money_console.presentation import activity_dialog as texts
from money_console.presentation.activity_dialog import (
    ActivityDialog,
    describe_change,
    describe_changes,
    describe_record,
)
from money_console.presentation.pages import TagsPage

pytestmark = pytest.mark.ui

NOON = datetime(2026, 12, 28, 15, 0, tzinfo=UTC)


def _record(number: int = 1, **values: object) -> ActivityRecord:
    subject = ActivitySubject(
        "Feria", "EXPENSE", Money(Decimal(12500), CurrencyUnit.CLP), "2026-12-05"
    )
    changes = (FieldChange("amount", "$10.000", "$12.500"), FieldChange("note", None, "Pan"))
    data = {
        "occurred_at": NOON,
        "entity_type": "Movement",
        "action": AuditAction.UPDATE,
        "subject": subject,
        "changes": changes,
    }
    return ActivityRecord(id=number, **(data | values))


@pytest.fixture
def records(context) -> list[ActivityRecord]:
    with context.services.activity._uow_factory() as uow:
        return uow.activity.records


@pytest.fixture
def opened(window, settle):
    def find() -> ActivityDialog:
        settle()
        return next(d for d in window.findChildren(ActivityDialog) if d.isVisible())

    return find


def test_every_stored_name_has_a_text_in_spanish() -> None:
    assert set(texts.FIELD_LABELS) == set(TRACKED_FIELDS)
    assert set(texts.ACTION_LABELS) == set(AuditAction)
    assert set(texts.RECORD_LABELS) == {*_SUBJECTS, "Backup"}
    assert {kind for kinds in texts.TYPE_FILTERS for kind in kinds} == set(texts.RECORD_LABELS)
    assert not set(MovementKind) - set(texts._WORDS)


def test_records_and_changes_are_described() -> None:
    record = _record()
    assert describe_record(record) == "Gasto · Feria · $12.500 · 05-12-2026"
    assert describe_changes(record) == "Monto: $10.000 → $12.500 · Nota: vacío → Pan"
    assert describe_change(FieldChange("ends_on", "2026-12-05", None)) == (
        "Hasta: 05-12-2026 (se quitó)"
    )
    assert describe_change(FieldChange("summary", None, None, is_private=True)) == (
        "Resumen del mes: cambió"
    )
    rate = _record(entity_type="ExchangeRate", subject=ActivitySubject("UF", "38000.550000"))
    assert describe_record(rate) == "UF · $38.000,55"
    month = _record(entity_type="KakeiboReview", subject=ActivitySubject(day="2026-11"))
    assert describe_record(month) == "noviembre de 2026"
    gone = _record(
        entity_type="Budget",
        action=AuditAction.DELETE,
        subject=None,
        changes=(FieldChange("planned_amount", "$40.000", None),),
    )
    assert (describe_record(gone), describe_changes(gone)) == ("Ya no existe", "Límite: $40.000")


def test_history_is_filtered_and_read_whole(window, records, opened, settle) -> None:
    deleted = _record(2, entity_type="Tag", action=AuditAction.DELETE, subject=None, changes=())
    records[:] = [_record(), deleted]
    window.open_history()
    dialog = opened()
    assert [r.id for r in dialog.table.records] == [1, 2]
    assert dialog.tabs.tabBar().isHidden(), "Without users there are no sign-ins."
    assert dialog.next_button.isHidden()
    dialog.table.selectRow(0)
    assert "Monto: $10.000 → $12.500" in dialog.detail_label.text()
    dialog.action_box.set_value((AuditAction.DELETE, AuditAction.SOFT_DELETE))
    settle()
    assert [r.id for r in dialog.table.records] == [2]
    dialog.type_box.set_value(("Account",))
    settle()
    assert not dialog.table.records and not dialog.page_label.text()


def test_history_goes_page_by_page(window, records, opened, settle, monkeypatch) -> None:
    monkeypatch.setattr("money_console.application.activity_service.ACTIVITY_PAGE", 2)
    monkeypatch.setattr(texts, "ACTIVITY_PAGE", 2)
    records[:] = [_record(number) for number in (1, 2, 3)]
    window.open_history()
    dialog = opened()
    assert dialog.next_button.isEnabled() and not dialog.previous_button.isEnabled()
    dialog.next_button.click()
    settle()
    assert [r.id for r in dialog.table.records] == [3]
    assert dialog.page_label.text().startswith("3 a 3")
    assert not dialog.next_button.isEnabled()
    dialog.previous_button.click()
    settle()
    assert len(dialog.table.records) == 2


def test_a_row_opens_its_own_history(window, context, records, opened, settle) -> None:
    tag = context.services.tags.create("viaje")
    window.open_section(TagsPage.title)
    settle()
    table = window.page(TagsPage).table
    table.select(tag.id)
    records[:] = [_record(entity_type="Tag", subject=ActivitySubject("viaje"))]
    action = next(a for a in table.build_menu().actions() if a.text() == "Ver historial")
    action.trigger()
    dialog = opened()
    assert dialog.criteria().entity_types == ("Tag",) and dialog.criteria().entity_id == tag.id
    assert dialog.name_label.text() == "Etiqueta: viaje"
    assert dialog.type_box.isHidden() and dialog.action_box.isHidden()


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
    window.open_history()
    dialog = opened()
    table = dialog.access_table
    assert source.asked == (["everyone"] if is_admin else ["ana"])
    assert table.model().columnCount() == (3 if is_admin else 2)
    shown = [table.model().index(0, c).data() for c in range(table.model().columnCount())]
    assert shown[-1] == "Intento fallido de entrar"
    if is_admin:
        assert shown[1] == "Nombre desconocido"
    window._auth = window._admin = None
