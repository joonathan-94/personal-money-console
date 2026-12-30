from __future__ import annotations

import re
from collections.abc import Iterator
from pathlib import Path

import pytest
from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QAction, QColor, QPalette, QShortcut, QTextCursor
from PySide6.QtWidgets import QApplication, QDialog, QWidget

import money_console.presentation as presentation
from money_console.domain.user import Role, User
from money_console.presentation import help as manual
from money_console.presentation.cat_companions import NAP_AFTER, TIPS
from money_console.presentation.dashboard_page import DashboardPage
from money_console.presentation.help import HelpWindow, fold, open_help, search, topics
from money_console.presentation.login_dialogs import LoginDialog
from money_console.presentation.main_window import MainWindow
from money_console.presentation.matrix_effects import CAPTION_ROLE
from money_console.presentation.motion import motion
from money_console.presentation.palettes import LOOKS, ThemeName
from money_console.presentation.task_runner import TaskRunner
from money_console.presentation.theme import apply_theme
from money_console.presentation.widgets import FormDialog

pytestmark = pytest.mark.ui

SOURCES = Path(presentation.__file__).parents[1]


@pytest.fixture
def help_window(qtbot) -> Iterator[HelpWindow]:
    parent = QWidget()
    qtbot.addWidget(parent)
    yield open_help(parent, "movimientos")


def _index(window: HelpWindow) -> list[str]:
    return [window.index.item(row).text() for row in range(window.index.count())]


def _visible_help(parent: QWidget) -> HelpWindow:
    return next(window for window in parent.findChildren(HelpWindow) if window.isVisible())


def _subclasses(kind: type) -> Iterator[type]:
    for child in kind.__subclasses__():
        yield child
        yield from _subclasses(child)


def test_every_file_is_in_the_index_and_its_links_work() -> None:
    assert {file.stem for file in manual.FOLDER.glob("*.md")} == set(topics())
    for topic in topics().values():
        assert topic.title and len(topic.searchable) > 200, topic.slug
        links = re.findall(r"\]\(([^)]*)\)", topic.markdown)
        assert all(link.startswith("tema:") for link in links), topic.slug
        assert {link.removeprefix("tema:") for link in links} <= set(topics()), topic.slug


def test_the_manual_names_things_as_the_application_does() -> None:
    """Texts in bold are names on screen: renaming a button must also change the manual."""
    source = "\n".join(file.read_text(encoding="utf-8") for file in SOURCES.glob("[ap]*/*.py"))
    missing = {
        (topic.slug, name)
        for topic in topics().values()
        for bold in re.findall(r"\*\*(.+?)\*\*", topic.markdown)
        for name in bold.split(" > ")
        if not re.search(rf'["\n]{re.escape(name)}[:…"\s]', source)
    }
    assert missing == set()


def test_the_manual_lists_every_shortcut(qtbot, context) -> None:
    context.user = User(1, "ana", Role.USER, "public")
    window = MainWindow(context, auth=object())
    qtbot.addWidget(window)
    keys = {a.shortcut().toString() for a in window.findChildren(QAction)} - {""}
    sections = {f"Ctrl+{digit}" for digit in range(10)}
    listed = set(re.findall(r"`([^`]+)`", topics()["atajos"].markdown))
    assert sections <= keys
    assert (keys - sections) | {"Ctrl+0", "Ctrl+9"} == listed - {"Enter", "Supr", "Esc", "↓"}
    window.idle_monitor.set_minutes(0)


def test_every_section_and_form_has_help(qtbot, context) -> None:
    window = MainWindow(context, admin=object())
    qtbot.addWidget(window)
    assert window.sections[-1].title == "Usuarios"
    assert all(section.help_topic in topics() for section in window.sections)
    assert len({section.help_topic for section in window.sections}) == len(window.sections)
    forms = [form for form in _subclasses(FormDialog) if form.__module__.startswith("money_")]
    assert len(forms) > 15
    assert all(form.help_topic in topics() for form in forms)


def test_help_opens_on_the_current_section(window, qtbot, settle) -> None:
    window.open_section("Metas")
    settle()
    window.stack.currentWidget().help_button.click()
    opened = _visible_help(window)
    assert opened.slug == "metas" and not opened.isModal()
    window.open_section("Reportes")
    settle()
    key = next(a for a in window.findChildren(QAction) if a.shortcut().toString() == "F1")
    key.trigger()
    assert _visible_help(window) is opened and opened.slug == "reportes"
    window.close()
    assert not opened.isVisible()


def test_home_explains_the_first_steps_until_there_is_an_account(window) -> None:
    window.page(DashboardPage).help_button.click()
    assert _visible_help(window).slug == "primeros-pasos"


def test_a_form_opens_its_own_help(window, context, qtbot, open_form, settle) -> None:
    context.services.categories.apply_base_seed()
    window.open_start_form()
    form = open_form()
    key = next(s for s in form.findChildren(QShortcut) if s.key().toString() == "F1")
    key.activated.emit()
    opened = _visible_help(form)
    assert opened.slug == "primeros-pasos"
    form.reject()
    qtbot.waitUntil(lambda: not any(w.isVisible() for w in _help_windows()))


def _help_windows() -> list[HelpWindow]:
    return [w for w in QApplication.topLevelWidgets() if isinstance(w, HelpWindow)]


def test_the_login_offers_help(qtbot) -> None:
    login = LoginDialog(object(), TaskRunner())
    qtbot.addWidget(login)
    login.show()
    button = next(b for b in login.buttons.buttons() if b.text() == "Ayuda")
    button.click()
    opened = _visible_help(login)
    assert opened.slug == "acceso"
    login.reject()
    assert login.result() == QDialog.DialogCode.Rejected and not opened.isVisible()


def test_search_ignores_accents_and_puts_titles_first() -> None:
    assert fold("ÁRBOL Ñandú 1º") == "arbol nandu 1º"
    assert search("CATEGORÍAS")[0].slug == "categorias"
    # A heading about it goes before the topics that only mention it.
    found = [topic.slug for topic in search("codigo recuperacion")]
    assert found[0] == "acceso" and "dudas" in found
    assert search("palabrainexistente") == []


def test_searching_marks_the_words(help_window, qtbot) -> None:
    assert help_window.index.item(0).data(CAPTION_ROLE) == "Para empezar"
    assert _index(help_window) == [topic.title for topic in topics().values()]
    help_window.search_edit.setText("comisión")
    assert help_window.slug == "transferencias" or "comision" in fold(
        help_window.text.toPlainText()
    )
    marks = help_window.text.extraSelections()
    assert marks and {fold(mark.cursor.selectedText()) for mark in marks} == {"comision"}
    assert not help_window.back_button.isEnabled()
    help_window.search_edit.setText("palabrainexistente")
    assert _index(help_window) == [] and help_window.no_results.isVisible()
    help_window.search_edit.clear()
    assert len(_index(help_window)) == len(topics())
    assert not help_window.text.extraSelections()


def test_the_text_and_the_index_are_even(help_window) -> None:
    index = help_window.index
    plain = [r for r in range(index.count()) if not index.item(r).data(CAPTION_ROLE)]
    assert len({index.visualItemRect(index.item(row)).height() for row in plain}) == 1
    block, spaced = help_window.text.document().begin(), []
    while block.isValid():
        if block.blockFormat().topMargin() == 16:
            spaced.append(block.blockFormat().headingLevel())
        block = block.next()
    assert spaced and set(spaced) == {2}


def test_links_and_going_back(help_window) -> None:
    help_window.text.anchorClicked.emit(QUrl("tema:cuentas"))
    assert help_window.slug == "cuentas"
    assert help_window.index.currentItem().text() == "Cuentas"
    help_window.index.setCurrentRow(0)
    help_window.back_button.click()
    assert help_window.slug == "cuentas"
    help_window.back_button.click()
    assert help_window.slug == "movimientos" and not help_window.back_button.isEnabled()


def _text_colors(window: HelpWindow) -> set[str]:
    colors = set()
    block = window.text.document().begin()
    while block.isValid():
        for part in block:
            style = part.fragment().charFormat()
            for brush in (style.foreground(), style.background()):
                if brush.style() != Qt.BrushStyle.NoBrush:
                    colors.add(brush.color().name())
        block = block.next()
    return colors


def test_the_manual_follows_the_theme(help_window, qtbot) -> None:
    app = QApplication.instance()
    for name in (ThemeName.LIGHT, ThemeName.MATRIX, ThemeName.DARK):
        apply_theme(app, name)
        look = LOOKS[name]
        expected = {look.heading, look.hover, look.accent}
        qtbot.waitUntil(lambda e=expected: _text_colors(help_window) == e)
        cursor = QTextCursor(help_window.text.document())
        cursor.movePosition(QTextCursor.MoveOperation.NextCharacter)
        assert cursor.charFormat().foreground().color() == QColor(look.heading)
        assert help_window.text.palette().color(QPalette.ColorRole.Text) == QColor(look.text)


def test_the_guide_cat_follows_the_reading_and_gives_advice(window, qtbot) -> None:
    help_window = open_help(window, "primeros-pasos")
    cat = help_window.guide
    for slug, prop in (("plan", "glasses"), ("reportes", "lens"), ("acceso", "lock")):
        help_window.open_topic(slug)
        assert cat.prop == prop
        cat.grab()
    for slug in ("ajustes", "movimientos", "primeros-pasos"):
        help_window.open_topic(slug)
        cat.grab()
    assert cat.tip == ""
    qtbot.mouseClick(cat, Qt.MouseButton.LeftButton)
    assert cat.tip == TIPS[0]
    cat.grab()
    flags = Qt.TextFlag.TextWordWrap.value
    height = cat.tip_height(cat.fontMetrics(), cat.width() - 24, flags)
    assert cat.fontMetrics().height() < height < cat.height() - 60, "Wrapped, and it fits."
    motion().enabled = True
    try:
        for _ in range(round((NAP_AFTER + 2) / 0.05)):
            cat._advance()
        assert cat.tip == "" and cat.is_napping
        cat.grab()
        cat.read_to(1.0)
        assert not cat.is_napping, "Reading wakes it up."
    finally:
        motion().enabled = False
