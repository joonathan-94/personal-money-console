from __future__ import annotations

import math
from datetime import date
from decimal import Decimal
from types import SimpleNamespace

import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QCheckBox, QDialogButtonBox, QLineEdit

from money_console.application import AccountInput
from money_console.domain.enums import AccountType, CurrencyUnit, KakeiboGroup, MovementKind
from money_console.presentation import rates_page
from money_console.presentation.login_dialogs import LoginDialog, RecoverDialog
from money_console.presentation.motion import motion
from money_console.presentation.palettes import ThemeName, Tone
from money_console.presentation.rates_page import RatesPage
from money_console.presentation.theme import apply_theme, tone_color
from money_console.presentation.widgets import (
    Column,
    EmptyState,
    FormDialog,
    Note,
    PrimaryButton,
    RecordTable,
)

pytestmark = pytest.mark.ui


def test_at_most_one_button_stands_out_in_each_section(window) -> None:
    found = {}
    for section in window.sections:
        page = window.page(section)
        buttons = page.findChildren(PrimaryButton)
        found[page.title] = [
            b.text() for b in buttons if not isinstance(b.parentWidget(), EmptyState)
        ]
    assert all(len(texts) <= 1 for texts in found.values()), found
    assert found["Inicio"] == ["Registrar gasto"]
    assert found["Presupuestos"] == ["Nuevo presupuesto"]


def test_bars_show_the_percentage_with_the_color_of_the_text(qtbot, qapp) -> None:
    apply_theme(qapp, ThemeName.LIGHT)
    table = RecordTable(
        (
            Column(
                "Uso",
                lambda r: f"{r.percent} %",
                numeric=True,
                color=lambda r: Tone.NEGATIVE if r.percent > 100 else None,
                percent=lambda r: r.percent,
            ),
        ),
        stretch=0,
    )
    qtbot.addWidget(table)
    table.resize(400, 300)
    table.show()
    table.set_records(
        [SimpleNamespace(id=n, percent=Decimal(n)) for n in (0, 1, 50, 100, 250, -20)]
    )
    image = table.viewport().grab().toImage()
    ratio = image.devicePixelRatio()

    def filled(row: int, color: QColor) -> float:
        """Part of the cell where the bar has its color."""
        area = table.visualRect(table.model().index(row, 0))
        y = round((area.bottom() - 4.5) * ratio)
        pixels = [image.pixelColor(x, y) for x in range(image.width())]
        near = [p for p in pixels if math.dist(p.getRgb()[:3], color.getRgb()[:3]) < 30]
        return len(near) / image.width()

    accent = table.palette().color(table.palette().ColorRole.Accent)
    parts = [filled(row, accent) for row in (0, 1, 2, 3, 5)]
    assert parts[0] == parts[4] == 0
    assert 0 < parts[1] < 0.05
    assert parts[2] == pytest.approx(0.48, abs=0.04)
    assert parts[3] > 0.9
    assert filled(4, tone_color(Tone.NEGATIVE)) > 0.9, "It never leaves its cell."
    index = table.model().index(0, 0)
    assert index.data(Qt.ItemDataRole.DisplayRole) == "0 %"


def test_only_the_latest_rates_are_listed(window, context, settle, monkeypatch) -> None:
    monkeypatch.setattr(rates_page, "MAX_SHOWN_RATES", 3)
    page = window.page(RatesPage)
    for number, is_cut in ((3, False), (4, True)):
        while len(context.services.rates.list_all()) < number:
            context.services.rates.register_manual(CurrencyUnit.USD, Decimal(9), date(2026, 1, 1))
        window.open_section(page.title)
        page.reload()
        settle()
        assert (len(page.table.records), page.limit_label.isVisible()) == (3, is_cut)


@pytest.mark.parametrize("theme", ThemeName)
def test_the_main_button_of_a_form_is_filled(
    window, context, settle, open_form, qapp, theme
) -> None:
    apply_theme(qapp, theme)
    window.open_section("Categorías")
    settle()
    window.stack.currentWidget().new_button.click()
    form = open_form()
    save, cancel = (
        form.buttons.button(kind)
        for kind in (QDialogButtonBox.StandardButton.Save, QDialogButtonBox.StandardButton.Cancel)
    )
    accent = form.palette().color(form.palette().ColorRole.Accent)
    # Near the lower border, away from the text.
    inside = [
        button.grab().toImage().pixelColor(button.width() // 2, button.height() - 5)
        for button in (save, cancel)
    ]
    assert math.dist(inside[0].getRgb(), accent.getRgb()) < 10
    assert math.dist(inside[1].getRgb(), accent.getRgb()) > 60


def test_forms_are_ready_to_type(qtbot, window, context, settle, open_form) -> None:
    context.services.accounts.create(
        AccountInput("Caja", AccountType.CASH, CurrencyUnit.CLP, Decimal(0), date(2026, 1, 1))
    )
    context.services.categories.create("Comida", KakeiboGroup.SURVIVAL)
    window.register(MovementKind.EXPENSE)
    form = open_form()
    qtbot.waitUntil(lambda: form.focusWidget() is form.description_edit)
    form.reject()

    login = LoginDialog(None, window.runner)
    recover = RecoverDialog(None, window.runner, login, "ana")
    for dialog, field in ((login, login.username_edit), (recover, recover.code_edit)):
        qtbot.addWidget(dialog)
        dialog.show()
        assert dialog.focusWidget() is field
        dialog.reject()


def test_what_a_form_explains_does_not_move_its_rows(qtbot, qapp, window) -> None:
    form = FormDialog("Prueba", window.runner, window)
    qtbot.addWidget(form)
    note, field = Note(parent=form, lines=2), QLineEdit(form)
    form.form.addRow("", note)
    form.form.addRow("Nombre:", field)
    form.show()
    place, word = field.y(), "casa "
    in_a_line = note.width() // note.fontMetrics().horizontalAdvance(word)
    for words in (1, in_a_line + 2):
        note.setText(word * words)
        qapp.processEvents()
        assert field.y() == pytest.approx(place, abs=2), words  # Heights are rounded.
    # A message takes the room of its text, and nothing more.
    height = form.height()
    form.show_error("Revisa el nombre.")
    needed = form.error_label.fontMetrics().height() + form.layout().spacing()
    assert form.height() - height == pytest.approx(needed, abs=2)


def test_a_form_grows_to_show_a_wider_row(qtbot, window) -> None:
    form = FormDialog("Prueba", window.runner, window)
    qtbot.addWidget(form)
    form.form.addRow("Nombre:", QLineEdit(form))
    check = QCheckBox("Una opción que solo aparece a veces " * 4, form)
    form.form.addRow("", check)
    form.form.setRowVisible(check, False)
    form.show()
    narrow = form.width()
    form.form.setRowVisible(check, True)
    form.make_room()
    assert check.sizeHint().width() <= check.width() < form.width()
    assert form.width() > narrow


@pytest.mark.parametrize("theme", [ThemeName.LIGHT, ThemeName.MATRIX])
def test_rows_never_cover_the_rounded_border(window, qapp, settle, theme) -> None:
    window.open_section("Movimientos")
    settle()
    table = window.stack.currentWidget().table
    window.set_theme(theme)
    table.show()
    qapp.processEvents()
    visible, area = table.viewport().mask(), table.viewport().rect()
    assert visible.contains(area.center()) and visible.contains(area.topLeft())
    assert not visible.contains(area.bottomLeft())
    table.resize(table.width(), table.height() + 30)
    assert table.viewport().mask().contains(area.bottomLeft()), "It follows the size."


def test_bars_fill_up_when_their_figures_arrive(qtbot) -> None:
    table = RecordTable(
        (Column("Uso", lambda r: f"{r.percent} %", percent=lambda r: r.percent),), stretch=0
    )
    qtbot.addWidget(table)
    table.show()
    motion().enabled = True
    try:
        table.set_records([SimpleNamespace(id=1, percent=Decimal(50))])
        qtbot.waitUntil(lambda: table.bar_fill < 1, timeout=1000)
        qtbot.waitUntil(lambda: table.bar_fill == 1, timeout=2000)
    finally:
        motion().enabled = False
