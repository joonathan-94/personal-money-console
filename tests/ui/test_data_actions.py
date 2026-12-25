from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest
from PySide6.QtWidgets import QFileDialog, QMessageBox

from money_console.application import AccountInput, MovementInput
from money_console.application.csv_service import CsvKind
from money_console.config.settings import load_settings
from money_console.domain.enums import AccountType, CurrencyUnit, KakeiboGroup, MovementKind
from money_console.presentation import data_actions
from money_console.presentation.data_actions import BusyDialog, ImportDialog
from money_console.presentation.pages import CategoriesPage


@pytest.fixture
def account(context) -> int:
    return context.services.accounts.create(
        AccountInput("Caja", AccountType.CASH, CurrencyUnit.CLP, Decimal(0), date(2026, 1, 1))
    ).id


@pytest.fixture
def choose(monkeypatch):
    """Answer the system dialogs with the given path."""

    def answer(path) -> None:
        for name in ("getSaveFileName", "getOpenFileName"):
            monkeypatch.setattr(QFileDialog, name, lambda *_args: (str(path), ""))

    return answer


@pytest.fixture
def messages(monkeypatch) -> list[str]:
    shown: list[str] = []
    for name in ("information", "warning"):
        monkeypatch.setattr(QMessageBox, name, lambda _parent, _title, text: shown.append(text))
    return shown


def _menu_texts(menu) -> list[str]:
    return [action.text() for action in menu.actions() if not action.isSeparator()]


def test_menu(window) -> None:
    file_menu = window.menuBar().actions()[0].menu()
    assert _menu_texts(file_menu) == [
        "Exportar a CSV",
        "Importar desde CSV",
        "Crear respaldo…",
        "Restaurar respaldo…",
        "Ajustes…",
        "Salir",
    ]
    assert _menu_texts(file_menu.actions()[0].menu()) == ["Movimientos…", "Cuentas…", "Categorías…"]


def test_export_csv(window, context, account, choose, settle, tmp_path) -> None:
    choose(tmp_path / "mis cuentas")
    window.data_actions.export_csv(CsvKind.ACCOUNTS)
    settle()
    content = (tmp_path / "mis cuentas.csv").read_bytes()
    assert content.startswith(b"\xef\xbb\xbfnombre;tipo;")
    assert "Caja;Efectivo;CLP;0;2026-01-01" in content.decode("utf-8-sig")
    assert context.settings.ui.last_export_dir == str(tmp_path)
    assert "guárdalo en un lugar seguro" in window.statusBar().currentMessage()


def test_import_csv(window, context, choose, settle, open_form, tmp_path) -> None:
    window.navigation.setCurrentRow(3)
    settle()
    path = tmp_path / "categorias.csv"
    path.write_text("nombre;grupo\nCafé;Opcional\n", encoding="cp1252")
    choose(path)
    window.data_actions.import_csv(CsvKind.CATEGORIES)
    dialog = open_form()
    assert "Filas nuevas: 1." in dialog.summary_label.text()
    assert context.services.categories.list_all() == ()
    dialog.submit()
    settle()
    page = window.pages[3]
    assert isinstance(page, CategoriesPage)
    assert [category.name for category in page.table.records] == ["Café"]


def test_import_with_errors_cannot_be_accepted(
    window, context, choose, settle, open_form, tmp_path
) -> None:
    path = tmp_path / "categorias.csv"
    path.write_text("nombre;grupo\nCafé;Opcional\nCine;Nada\n", encoding="utf-8")
    choose(path)
    window.data_actions.import_csv(CsvKind.CATEGORIES)
    dialog = open_form()
    assert isinstance(dialog, ImportDialog)
    assert [issue.row for issue in dialog.table.records] == [3]
    assert not dialog.accept_button.isVisible()
    dialog.reject()
    assert context.services.categories.list_all() == ()


def test_long_lists_of_skipped_rows_are_cut(
    window, context, choose, settle, open_form, tmp_path
) -> None:
    context.services.categories.create("Café", KakeiboGroup.OPTIONAL)
    path = tmp_path / "categorias.csv"
    path.write_text("nombre;grupo\n" + "Café;Opcional\n" * 600, encoding="utf-8")
    choose(path)
    window.data_actions.import_csv(CsvKind.CATEGORIES)
    dialog = open_form()
    assert "Filas omitidas: 600. Se muestran las primeras 500." in dialog.summary_label.text()
    assert len(dialog.table.records) == 500


def test_unreadable_files_are_explained(window, choose, settle, messages, tmp_path) -> None:
    path = tmp_path / "foto.csv"
    path.write_bytes(b"\x81\x00\xff")
    choose(path)
    window.data_actions.import_csv(CsvKind.ACCOUNTS)
    settle()
    path = tmp_path / "otro.json"
    path.write_text("{}", encoding="utf-8")
    choose(path)
    window.data_actions.restore_backup()
    settle()
    assert "no es un archivo de texto" in messages[0]
    assert "no es un respaldo" in messages[1]


def test_restore_backup(
    window, context, account, choose, settle, messages, tmp_path, monkeypatch
) -> None:
    services = context.services
    services.movements.create(
        MovementInput(account, MovementKind.INCOME, Decimal(1), date(2026, 1, 2))
    )
    choose(tmp_path / "respaldo")
    window.data_actions.create_backup()
    settle()
    backup = tmp_path / "respaldo.json"
    assert context.settings.ui.last_backup_dir == str(tmp_path)
    context.settings.ui.default_account_id = account
    context.settings.ui.default_category_id = 99

    # The restored account gets another internal id.
    with services.accounts._uow_factory() as uow:
        stored = uow.accounts.rows

    def change_ids() -> None:
        moved = stored.pop(account)
        moved.id = 50
        stored[50] = moved

    uow.backups.on_replace = change_ids
    old_page = window.movements_page
    window.navigation.setCurrentRow(1)
    settle()

    questions = []

    def answer(accepted: bool):
        def confirm(_parent, _title, question, _accept_text) -> bool:
            questions.append(question)
            return accepted

        return confirm

    choose(backup)
    for accepted in (False, True):
        monkeypatch.setattr(data_actions, "confirm", answer(accepted))
        window.data_actions.restore_backup()
        settle()
        assert (account in stored) is not accepted
    assert "Cuentas: 0" in questions[0]
    assert "TODOS los datos" in questions[0]

    (copy,) = context.paths.backup_dir.glob("seguridad_*.json")
    assert str(copy) in messages[0]
    assert window.findChildren(BusyDialog) == [] or not any(
        dialog.isVisible() for dialog in window.findChildren(BusyDialog)
    )
    assert window.movements_page is not old_page
    assert window.stack.count() == len(window.pages)
    assert window.stack.currentWidget() is window.dashboard_page
    assert window.navigation.currentRow() == 0
    saved = load_settings(context.paths, env_files=(), environ={}).ui
    assert (saved.default_account_id, saved.default_category_id) == (50, None)

    # Quick actions work on the new pages.
    window.dashboard_page.review_button.click()
    assert window.stack.currentWidget() is window.review_page


def test_busy_dialog_cannot_be_dismissed(qtbot, window) -> None:
    dialog = BusyDialog("Restaurando…", window)
    dialog.open()
    dialog.reject()
    dialog.close()
    assert dialog.isVisible()
    dialog.finish()
    assert not dialog.isVisible()
