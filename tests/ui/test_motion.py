from __future__ import annotations

import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QPalette
from PySide6.QtWidgets import QPushButton, QStackedWidget, QVBoxLayout, QWidget

from money_console.presentation.motion import PageFade, Ripple, motion
from money_console.presentation.palettes import LOOKS, ThemeName
from money_console.presentation.theme import apply_theme
from money_console.presentation.widgets import ChoiceBox


@pytest.fixture
def window(qtbot, qapp):
    widget = QWidget()
    layout = QVBoxLayout(widget)
    widget.combo = ChoiceBox({1: "Uno", 2: "Dos"}, widget)
    widget.button = QPushButton("Guardar", widget)
    widget.stack = QStackedWidget(widget)
    widget.stack.addWidget(QWidget())
    widget.stack.addWidget(QWidget())
    for child in (widget.combo, widget.button, widget.stack):
        layout.addWidget(child)
    qtbot.addWidget(widget)
    widget.show()
    motion().enabled = True
    yield widget
    motion().enabled = False
    apply_theme(qapp, ThemeName.SYSTEM)


@pytest.mark.ui
def test_open_list_does_not_keep_the_colors_of_the_console_theme(window, qapp, qtbot) -> None:
    apply_theme(qapp, ThemeName.DARK)
    window.combo.view()  # The list must exist before the console theme paints it.
    apply_theme(qapp, ThemeName.MATRIX)
    qtbot.wait(100)
    window.combo.showPopup()
    qtbot.wait(300)
    window.combo.hidePopup()
    qtbot.wait(100)
    apply_theme(qapp, ThemeName.DARK)
    qtbot.wait(100)
    color = window.combo.view().palette().color(QPalette.ColorRole.Text)
    assert color.name() != LOOKS[ThemeName.MATRIX].text


@pytest.mark.ui
def test_list_fades_in_completely(window, qtbot) -> None:
    window.combo.showPopup()
    popup = window.combo.view().window()
    qtbot.waitUntil(lambda: popup.windowOpacity() == 1.0)
    window.combo.hidePopup()


@pytest.mark.ui
def test_button_and_section_animations_remove_themselves(window, qtbot) -> None:
    qtbot.mouseClick(window.button, Qt.MouseButton.LeftButton)
    motion().show_page(window.stack, window.stack.widget(1))
    assert window.stack.currentIndex() == 1
    assert window.button.findChildren(Ripple)
    assert window.stack.findChildren(PageFade)
    qtbot.waitUntil(lambda: not window.button.findChildren(Ripple), timeout=2000)
    qtbot.waitUntil(lambda: not window.stack.findChildren(PageFade), timeout=2000)


@pytest.mark.ui
def test_nothing_moves_when_turned_off(window, qtbot) -> None:
    motion().set_enabled(False)
    qtbot.mouseClick(window.button, Qt.MouseButton.LeftButton)
    motion().show_page(window.stack, window.stack.widget(1))
    assert window.stack.currentIndex() == 1
    assert not window.button.findChildren(Ripple)
    assert not window.stack.findChildren(PageFade)
