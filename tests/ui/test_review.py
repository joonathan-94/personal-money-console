from __future__ import annotations

from datetime import date

import pytest

from money_console.application import ReviewInput
from money_console.domain.period import Period
from money_console.presentation import review_page
from money_console.presentation.review_page import ReviewPage

pytestmark = pytest.mark.ui


@pytest.fixture
def page(window, settle) -> ReviewPage:
    page = next(page for page in window.pages if isinstance(page, ReviewPage))
    window.navigation.setCurrentRow(window.pages.index(page))
    settle()
    return page


def test_write_edit_and_delete_a_review(page, open_form, settle, monkeypatch) -> None:
    assert "aún no tiene una revisión" in page.review_text.toPlainText()
    assert [row.label.strip() for row in page.table.records][:2] == ["Ingresos", "Gastos"]
    assert page.table.verticalScrollBar().maximum() == 0
    page.write_button.click()
    form = open_form()
    form.submit()
    settle()
    assert "al menos una" in form.error_label.text()
    form.answers["summary"].setPlainText("Gasté <b>menos</b>\nque antes")
    form.submit()
    settle()
    assert "Gasté <b>menos</b>\nque antes" in page.review_text.toPlainText()
    assert len(page.history_table.records) == 1

    assert page.write_button.text() == "Editar revisión"
    page.write_button.click()
    form = open_form()
    assert form.answers["summary"].toPlainText() == "Gasté <b>menos</b>\nque antes"
    form.answers["what_worked"].setPlainText("Anotar todo")
    form.submit()
    settle()
    assert "Anotar todo" in page.review_text.toPlainText()

    monkeypatch.setattr(review_page, "confirm", lambda *_: True)
    page.delete_button.click()
    settle()
    assert page.history_table.records == ()
    assert not page.delete_button.isEnabled()


def test_unsaved_answers_need_confirmation(page, open_form, monkeypatch) -> None:
    answers = iter([False, True])
    monkeypatch.setattr(review_page, "confirm", lambda *_: next(answers))
    page.write_button.click()
    form = open_form()
    form.answers["summary"].setPlainText("Borrador")
    # Loading text by code is not an edition; typing it is.
    form.answers["summary"].document().setModified(True)
    form.reject()
    assert form.isVisible()
    form.reject()
    assert not form.isVisible()


def test_history_opens_other_months(page, context, settle) -> None:
    context.services.reviews.save(
        Period(2025, 3), ReviewInput(date(2025, 4, 1), summary="Marzo tranquilo")
    )
    page.reload()
    settle()
    page.history_table.selectRow(0)
    page.history_table.doubleClicked.emit(page.history_table.model().index(0, 0))
    settle()
    assert page.period_label.text() == "marzo de 2025"
    assert "Marzo tranquilo" in page.review_text.toPlainText()

    page.current_button.click()
    page.next_button.click()
    settle()
    assert not page.write_button.isEnabled()
