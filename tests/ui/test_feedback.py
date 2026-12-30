"""What people see and can do right where they are: marks, notices, menus and figures."""

from __future__ import annotations

import threading
from dataclasses import dataclass
from decimal import Decimal
from itertools import pairwise

import pytest
from PySide6.QtCore import QEvent, QPoint, QPointF, Qt
from PySide6.QtGui import (
    QColor,
    QContextMenuEvent,
    QEnterEvent,
    QGuiApplication,
    QImage,
    QMouseEvent,
    QWheelEvent,
)
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QMenu,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from money_console.application import AccountInput, MovementInput
from money_console.domain.enums import AccountType, CurrencyUnit, MovementKind
from money_console.domain.period import Period
from money_console.presentation.matrix_effects import CAPTION_HEIGHT, CAPTION_ROLE
from money_console.presentation.motion import Fade, Scrim, StateFade, motion
from money_console.presentation.movements_page import MovementsPage
from money_console.presentation.palettes import LOOKS, ThemeName, Tone
from money_console.presentation.review_page import ReviewPage
from money_console.presentation.theme import apply_theme
from money_console.presentation.toast import Toast
from money_console.presentation.widgets import (
    ChoiceBox,
    Column,
    DateEdit,
    FormDialog,
    NumberEdit,
    RecordTable,
    confirm,
)

pytestmark = pytest.mark.ui


@dataclass(frozen=True)
class Row:
    id: int
    name: str


@pytest.fixture
def moving(qapp):
    motion().enabled = True
    yield
    motion().enabled = False


@pytest.fixture
def table(qtbot):
    window = QWidget()
    table = RecordTable((Column("Nombre", lambda r: r.name),), stretch=0, parent=window)
    layout = QVBoxLayout(window)
    layout.addWidget(table)
    table.clicked_names = []
    for name in ("Editar", "Pausar", "Eliminar"):
        button = QPushButton(name, window)
        button.clicked.connect(lambda _checked=False, n=name: table.clicked_names.append(n))
        layout.addWidget(button)
        setattr(table, name.lower(), button)
    table.set_actions(table.editar, table.pausar, delete=table.eliminar)
    table.set_records([Row(1, "Uno"), Row(2, "Dos"), Row(3, "Tres")])
    qtbot.addWidget(window)
    window.resize(400, 400)
    window.show()
    yield table  # The window lives as long as this function.


@pytest.fixture
def movements(window, context, settle) -> MovementsPage:
    services, start = context.services, Period.current().start
    services.categories.apply_base_seed()
    account = services.accounts.create(
        AccountInput(
            "Billetera", AccountType.CASH, CurrencyUnit.CLP, Decimal(0), Period.current().start
        )
    )
    category = services.categories.list_all()[0]
    for amount in (1000, 2000):
        services.movements.create(
            MovementInput(
                account_id=account.id,
                kind=MovementKind.EXPENSE,
                amount=Decimal(amount),
                occurred_on=start,
                category_id=category.id,
            )
        )
    window.open_section("Movimientos")
    settle()
    return window.page(MovementsPage)


def _wheel(widget: QWidget) -> None:
    place = QPointF(widget.rect().center())
    event = QWheelEvent(
        place,
        widget.mapToGlobal(place),
        QPoint(),
        QPoint(0, -120),
        Qt.MouseButton.NoButton,
        Qt.KeyboardModifier.NoModifier,
        Qt.ScrollPhase.NoScrollPhase,
        False,
    )
    QApplication.sendEvent(widget, event)


def _move(widget: QWidget, place: QPointF) -> None:
    event = QMouseEvent(
        QEvent.Type.MouseMove,
        place,
        widget.mapToGlobal(place),
        Qt.MouseButton.NoButton,
        Qt.MouseButton.NoButton,
        Qt.KeyboardModifier.NoModifier,
    )
    QApplication.sendEvent(widget, event)


@pytest.mark.parametrize("theme", [ThemeName.LIGHT, ThemeName.DARK, ThemeName.MATRIX])
def test_a_checked_box_has_a_mark_and_not_only_a_color(qtbot, qapp, theme) -> None:
    apply_theme(qapp, theme)
    box = QCheckBox()
    qtbot.addWidget(box)
    box.setChecked(True)
    box.show()
    image = box.grab().toImage().convertToFormat(QImage.Format.Format_RGB32)
    inside = {
        image.pixelColor(x, y).name()
        for x in range(4, min(image.width(), 14))
        for y in range(image.height() // 2 - 3, image.height() // 2 + 3)
    }
    look = LOOKS[theme]
    assert QColor(look.accent).name() in inside
    distances = [abs(QColor(c).lightness() - QColor(look.window).lightness()) for c in inside]
    assert min(distances) < 25


def test_the_wheel_only_changes_the_field_in_use(qtbot) -> None:
    window = QWidget()
    layout = QVBoxLayout(window)
    other = QPushButton("Otro", window)
    combo, day = ChoiceBox({1: "Uno", 2: "Dos"}, window), DateEdit(parent=window)
    number = NumberEdit(1, 9, 5, window)
    for widget in (other, combo, day, number):
        layout.addWidget(widget)
    qtbot.addWidget(window)
    window.show()
    window.activateWindow()
    other.setFocus()
    before = day.value()
    for widget in (combo, day, number):
        _wheel(widget)
    assert (combo.value(), day.value(), number.value()) == (1, before, 5)
    qtbot.waitUntil(window.isActiveWindow)
    combo.setFocus()
    _wheel(combo)
    assert combo.value() == 2


def test_a_list_shows_long_names_whole(qtbot) -> None:
    combo = ChoiceBox({1: "Uno", 2: "Una cuenta con un nombre bastante largo para la caja"})
    combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
    combo.setMinimumContentsLength(4)
    qtbot.addWidget(combo)
    combo.show()
    combo.resize(90, combo.height())
    combo.showPopup()
    assert combo.view().viewport().width() >= combo.view().sizeHintForColumn(0)
    combo.hidePopup()


def test_rows_offer_what_their_buttons_do(table, qtbot, monkeypatch) -> None:
    qtbot.keyClick(table, Qt.Key.Key_Return)
    qtbot.keyClick(table, Qt.Key.Key_Delete)
    assert table.clicked_names == []  # Nothing is selected yet.
    table.selectRow(1)
    qtbot.keyClick(table, Qt.Key.Key_Return)
    qtbot.keyClick(table, Qt.Key.Key_Delete)
    assert table.clicked_names == ["Editar", "Eliminar"]

    table.pausar.setEnabled(False)
    menu = table.build_menu()
    assert [a.text() for a in menu.actions() if not a.isSeparator()] == ["Editar", "Eliminar"]
    menu.actions()[0].trigger()
    assert table.clicked_names[-1] == "Editar"

    opened = []
    monkeypatch.setattr(QMenu, "popup", lambda menu, _place: opened.append(menu))
    row = table.visualRect(table.model().index(2, 0)).center()
    for place in (row, QPoint(row.x(), table.viewport().height() - 3)):
        event = QContextMenuEvent(QContextMenuEvent.Reason.Mouse, place, QPoint())
        QApplication.sendEvent(table.viewport(), event)
        assert len(opened) == 1  # Nothing under the second one.

    # Enter never does what deletes, not even when it is the only thing left.
    table.editar.setEnabled(False)
    qtbot.keyClick(table, Qt.Key.Key_Return)
    assert table.clicked_names == ["Editar", "Eliminar", "Editar"]


def test_the_whole_row_under_the_mouse_is_marked(table) -> None:
    second = table.visualRect(table.model().index(1, 0)).center()
    _move(table.viewport(), QPointF(second))
    assert table.hovered_row == 1
    QApplication.sendEvent(table, QEvent(QEvent.Type.Leave))
    assert table.hovered_row == -1


def test_a_table_turns_into_its_new_content_only_when_it_changes(table, moving) -> None:
    table.set_records(list(table.records))
    assert not table.findChildren(Fade)
    table.set_records([Row(1, "Uno")])
    assert table.findChildren(Fade)


def test_the_field_to_correct_is_marked(window, movements, open_form) -> None:
    window.register(MovementKind.EXPENSE)
    form = open_form()
    form.submit()
    assert form.error_label.text() == "Escribe un monto."
    assert form.amount_edit.property("invalid") is True
    assert form.focusWidget() is form.amount_edit
    form.amount_edit.setText("1.500")
    form.submit()
    assert form.amount_edit.property("invalid") is False
    assert form.category_box.property("invalid") is True
    form.reject()


def test_a_slow_save_says_so(window, qtbot) -> None:
    release = threading.Event()

    class SlowForm(FormDialog):
        help_topic = "cuentas"

        def build_operation(self):
            return lambda: release.wait(5)

    form = SlowForm("Lento", window.runner, window, accept_text="Registrar")
    form.open()
    form.submit()
    assert form.accept_button.text() == "Registrar"  # Most saves end before it is noticed.
    qtbot.waitUntil(lambda: form.accept_button.text() == "Un momento…")
    with qtbot.waitSignal(form.completed):
        release.set()


def test_what_deletes_is_not_the_main_button(qtbot, monkeypatch) -> None:
    seen = []

    def answer(box: QMessageBox) -> int:
        seen.append(
            {b.text(): (b.property("danger"), b.property("primary")) for b in box.buttons()}
        )
        assert box.defaultButton().text() == "Cancelar"
        return 0

    monkeypatch.setattr(QMessageBox, "exec", answer)
    parent = QWidget()
    qtbot.addWidget(parent)
    assert not confirm(parent, "Eliminar", "¿Eliminar?", "Eliminar", danger=True)
    assert not confirm(parent, "Guardar", "¿Guardar?", "Guardar")
    assert seen[0]["Eliminar"] == (True, None)
    assert seen[1]["Guardar"] == (None, True)


@pytest.mark.parametrize("animated", [True, False])
def test_notices_come_and_go(qtbot, animated) -> None:
    window = QWidget()
    qtbot.addWidget(window)
    window.resize(500, 300)
    window.show()
    area = QWidget(window)
    area.setGeometry(100, 20, 400, 280)
    area.show()
    toast = Toast(window, area)
    motion().enabled = animated
    toast.show_message("Gasto guardado")
    height = toast.height()
    assert toast.text == toast.accessibleName() == "Gasto guardado"
    toast.show_message("No se pudo guardar. " * 6, Tone.WARNING)
    assert toast.height() > height and area.geometry().contains(toast.geometry())
    qtbot.waitUntil(lambda: toast.y() > area.y())
    toast.dismiss()
    qtbot.waitUntil(lambda: not toast.isVisible())
    assert toast.text == ""
    motion().enabled = False


def test_every_section_is_in_sight_and_the_mark_reaches_it(window, qtbot, settle, moving) -> None:
    menu = window.navigation
    if QGuiApplication.platformName() == "windows":  # The sizes are for its fonts.
        assert not menu.verticalScrollBar().isVisible()
    start = menu.mark_area()
    window.open_section("Movimientos")
    assert menu.currentItem().data(CAPTION_ROLE)
    qtbot.waitUntil(lambda: menu._mark == menu.mark_area() != start)
    row = menu.visualItemRect(menu.currentItem())
    assert menu.mark_area().height() == row.height() - CAPTION_HEIGHT
    settle()


@pytest.mark.parametrize("theme", [ThemeName.LIGHT, ThemeName.DARK])
def test_the_mark_of_the_menu_stretches_only_in_the_light_theme(window, qapp, theme) -> None:
    window.set_theme(theme)
    menu = window.navigation
    start = menu.mark_area()
    window.open_section("Metas")
    menu._from = start
    menu._move_mark(0.4)
    height = menu.mark_area().height()
    assert (menu._mark.height() > height + 1) == (theme == ThemeName.LIGHT)
    assert start.top() < menu._mark.top() + menu._mark.height() / 2 < menu.mark_area().bottom()
    menu._move_mark(1.0)
    assert menu._mark == menu.mark_area()


@pytest.mark.parametrize("animated", [True, False])
def test_the_window_dims_behind_a_form(window, movements, open_form, qtbot, animated) -> None:
    motion().enabled = animated
    window.register(MovementKind.EXPENSE)
    form = open_form()
    qtbot.waitUntil(lambda: any(scrim.isVisible() for scrim in window.findChildren(Scrim)))
    form.reject()
    qtbot.waitUntil(lambda: not any(scrim.isVisible() for scrim in window.findChildren(Scrim)))
    assert len(window.findChildren(Scrim)) == 1
    motion().enabled = False


def test_choosing_a_row_does_not_move_the_table(movements, qtbot) -> None:
    qtbot.wait(20)
    before = movements.table.geometry()
    movements.table.selectRow(1)
    qtbot.wait(20)
    assert movements.table.geometry() == before
    assert "Gasto de" in movements.detail_label.text()


def test_the_review_form_fits_in_a_small_screen(window, settle, open_form) -> None:
    window.open_section("Revisión Kakeibo")
    settle()
    window.page(ReviewPage).write_button.click()
    form = open_form()
    assert form.height() <= 660
    assert form.minimumSizeHint().height() <= 560
    answers = list(form.answers.values())
    for above, below in pairwise(answers):
        assert above.geometry().bottom() < below.geometry().top()
    form.reject()


def test_buttons_change_little_by_little(qtbot, moving) -> None:
    button, box = QPushButton("Guardar"), QCheckBox("Incluir")
    for widget in (button, box):
        qtbot.addWidget(widget)
        widget.show()
    place = QPointF(5, 5)
    QApplication.sendEvent(button, QEnterEvent(place, place, place))
    assert button.findChildren(StateFade)
    qtbot.waitUntil(lambda: not button.findChildren(StateFade))
    qtbot.mouseClick(box, Qt.MouseButton.LeftButton, pos=QPoint(8, box.height() // 2))
    assert box.isChecked() and box.findChildren(StateFade)
    qtbot.waitUntil(lambda: not box.findChildren(StateFade))


def test_locking_leaves_no_list_half_open(qtbot, moving) -> None:
    combo = ChoiceBox({1: "Uno"})
    qtbot.addWidget(combo)
    combo.show()
    combo.showPopup()
    popup = combo.view().window()
    assert popup.windowOpacity() < 1.0
    motion().finish_popups()
    assert popup.windowOpacity() == 1.0
    combo.hidePopup()
