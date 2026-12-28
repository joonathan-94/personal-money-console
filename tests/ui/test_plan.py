from __future__ import annotations

from dataclasses import replace
from datetime import date
from decimal import Decimal

import pytest

from money_console.application import AccountInput, MovementInput, PlanInput
from money_console.application.dto import CushionDTO, ProjectionDTO
from money_console.domain.enums import AccountType, CurrencyUnit, KakeiboGroup, MovementKind
from money_console.domain.money import Money
from money_console.domain.monthly_plan import guide_spending
from money_console.domain.period import Period, business_today
from money_console.presentation import plan_page
from money_console.presentation.dashboard_page import DashboardPage
from money_console.presentation.formatting import format_months
from money_console.presentation.palettes import Tone
from money_console.presentation.plan_page import PlanPage, describe_today
from money_console.presentation.review_page import ReviewPage

pytestmark = pytest.mark.ui

CURRENT = Period.current()
PLAN = PlanInput(Decimal(1_000_000), Decimal(100_000))


def clp(amount: int) -> Money:
    return Money(Decimal(amount), CurrencyUnit.CLP)


@pytest.fixture
def bank(context) -> int:
    return context.services.accounts.create(
        AccountInput(
            "Banco", AccountType.CHECKING, CurrencyUnit.CLP, Decimal(50_000), date(2026, 1, 1)
        )
    ).id


@pytest.fixture
def page(window, settle) -> PlanPage:
    window.open_section("Plan del mes")
    settle()
    return window.page(PlanPage)


def test_create_edit_and_delete_a_plan(page, context, open_form, settle, monkeypatch) -> None:
    assert page.empty_state.isVisible() and page.table.isHidden()
    assert not page.delete_button.isEnabled()
    page.empty_state.buttons[0].click()
    form = open_form()
    assert form.result_label.text() == "Tus gastos fijos del mes suman $0."
    form.income_edit.setText("100.000")
    form.savings_edit.setText("200.000")
    form.submit()
    settle()
    assert "mayor que los ingresos" in form.error_label.text()
    form.savings_edit.clear()  # Saving nothing is also a plan.
    assert form.result_label.text().endswith("Quedarían $100.000 para el resto.")
    form.currency_box.set_value(CurrencyUnit.USD)
    assert "Quedarían" not in form.result_label.text()
    form.currency_box.set_value(CurrencyUnit.CLP)
    form.submit()
    settle()
    assert page.empty_state.isHidden() and page.table.isVisible()
    assert [str(row.amount) for row in page.table.records][-1] == "$100.000"
    assert page.today_tile.isVisible() and page.rest_tile.accessibleName().endswith(" $100.000")

    page.edit_button.click()
    form = open_form()
    assert (form.income_edit.text(), form.savings_edit.text()) == ("100.000", "0")
    form.savings_edit.setText("25.000")
    form.submit()
    settle()
    assert page.table.records[1].amount == clp(-25_000)

    page.next_button.click()
    settle()
    assert page.today_tile.isHidden() and page.projection_tile.isHidden()
    page.edit_button.click()
    form = open_form()
    assert (form.income_edit.text(), form.savings_edit.text()) == ("100.000", "25.000")
    form.reject()
    page.current_button.click()
    settle()

    monkeypatch.setattr(plan_page, "confirm", lambda *_, **_options: True)
    page.delete_button.click()
    settle()
    assert page.empty_state.isVisible() and page.edit_button.text() == "Crear plan"


def test_what_the_plan_says_about_today(context, bank) -> None:
    context.services.plans.save(CURRENT, PLAN)
    plan = context.services.plans.get_period(CURRENT).plan
    wednesday, monday = date(2026, 12, 16), date(2026, 12, 28)

    def describe(remaining: int, spent_today: int, day: date, available: int = 900_000):
        guide = guide_spending(clp(remaining), clp(spent_today), day)
        return describe_today(
            replace(plan, available=clp(available), remaining=clp(remaining), guide=guide)
        )

    assert describe(538_000, 20_000, wednesday) == (clp(14_875), "Hasta el domingo: $154.375", None)
    assert describe(40_000, 0, monday) == (clp(10_000), "Hasta fin de mes: $40.000", None)
    assert describe(28_000, 12_000, monday) == (
        clp(0),
        "Hoy te pasaste por $2.000",
        Tone.WARNING,
    )
    assert describe(-500, 0, monday) == (clp(0), "Superaste el plan por $500", Tone.NEGATIVE)
    assert describe(-700, 0, monday, available=-200) == (
        clp(0),
        "Al plan le faltan $200",
        Tone.NEGATIVE,
    )


def test_projection_and_cushion(page, context, settle) -> None:
    context.services.plans.save(CURRENT, PLAN)
    view = context.services.plans.get_period(CURRENT)
    tile = page.projection_tile

    def project(expense: int | None, average: int | None = None, plan=view.plan) -> str:
        page._show_projection(
            ProjectionDTO(
                None if expense is None else clp(expense),
                None if average is None else clp(average),
            ),
            plan,
        )
        return tile.detail_label.text()

    assert project(None) == "Se calcula desde el día 7"
    assert project(900_000) == "Podrías ahorrar $100.000"
    assert tile.detail_label._tone is Tone.POSITIVE
    project(900_001)
    assert tile.detail_label._tone is Tone.WARNING
    assert project(1_000_010) == "Te faltarían $10"
    assert project(500, 400, plan=None) == "Tu promedio es $400"
    assert project(500, plan=None) == "Si sigues a este ritmo"

    cushion = CushionDTO(
        clp(900), 1, clp(200), clp(400), Decimal("4.5"), Decimal("2.25"), frozenset()
    )
    page._show_cushion(cushion)
    tile = page.cushion_tile
    assert (tile.value_label.text(), page.cushion_note.isVisible()) == ("4,5 meses", True)
    assert tile.detail_label.text() == "Solo con lo indispensable. Con todo: 2,2 meses"
    assert "En el último mes completo gastaste $400 al mes" in page.cushion_note.text()
    page._show_cushion(replace(cushion, essential_months=None))
    assert tile.value_label.text() == "2,2 meses"
    page._show_cushion(replace(cushion, months=0, essential_months=None, total_months=None))
    assert (tile.value_label.text(), page.cushion_note.isVisible()) == ("—", False)


def test_months_are_rounded_down() -> None:
    texts = [format_months(Decimal(value)) for value in ("0", "0.99", "1.04", "12.59", "100")]
    assert texts == ["0 meses", "0,9 meses", "1 mes", "12,5 meses", "Más de 99 meses"]


def test_home_shows_today_only_with_a_plan(window, context, bank, settle) -> None:
    home = window.page(DashboardPage)
    home.reload()
    settle()
    assert home.plan_button.isHidden()

    context.services.plans.save(CURRENT.shift(-1), PLAN)
    home.reload()
    settle()
    assert home.plan_button.isVisible()
    assert home.plan_button.today_label.text() == "Crear el plan del mes"

    context.services.plans.save(CURRENT, PLAN)
    category = context.services.categories.create("Comida", KakeiboGroup.SURVIVAL).id
    context.services.movements.create(
        MovementInput(
            bank,
            MovementKind.EXPENSE,
            Decimal(900_001),
            business_today(),
            category_id=category,
        )
    )
    home.reload()
    settle()
    assert home.plan_button.today_label.text() == "Puedes gastar hoy: $0"
    assert home.plan_button.detail_label.text() == "Superaste el plan por $1"
    home.plan_button.click()
    settle()
    assert window.stack.currentWidget().title == "Plan del mes"


def test_the_review_shows_what_was_planned(window, context, open_form, settle) -> None:
    context.services.plans.save(CURRENT, PLAN)
    window.open_section("Revisión Kakeibo")
    settle()
    review = window.page(ReviewPage)
    reminder = "Tu plan era ahorrar $100.000. Ingresos menos gastos: $0."
    assert reminder in review.review_text.toPlainText()
    review.write_button.click()
    form = open_form()
    form.answers["summary"].setPlainText("Bien")
    form.submit()
    settle()
    assert reminder in review.review_text.toPlainText()
