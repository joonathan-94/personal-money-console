from __future__ import annotations

import pytest

from money_console.bootstrap import bootstrap
from money_console.infrastructure.database import DatabaseDiagnostics, MigrationError
from money_console.infrastructure.provisioning import ProvisioningError
from money_console.presentation import diagnostic_dialog
from money_console.presentation.diagnostic_dialog import (
    ENV_KEY,
    CreateDatabaseDialog,
    DiagnosticDialog,
)


@pytest.fixture
def dialog(qtbot, isolated_paths, tmp_path, monkeypatch) -> DiagnosticDialog:
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv(ENV_KEY, raising=False)
    monkeypatch.setattr("money_console.bootstrap.configure_logging", lambda *_: None)
    widget = DiagnosticDialog(bootstrap(paths=isolated_paths, env_files=()))
    qtbot.addWidget(widget)
    return widget


@pytest.mark.ui
def test_failed_check_replaces_previous_result(dialog, monkeypatch, qtbot) -> None:
    monkeypatch.setattr(
        diagnostic_dialog,
        "check_database_diagnostics",
        lambda *_, **__: DatabaseDiagnostics(available=True, message="todo bien"),
    )
    dialog._test_connection()
    qtbot.waitUntil(lambda: dialog.status_label.text() == "todo bien")
    assert dialog.save_button.isEnabled()

    def fail(*_: object, **__: object) -> None:
        raise RuntimeError("boom")

    monkeypatch.setattr(diagnostic_dialog, "check_database_diagnostics", fail)
    dialog._test_connection()
    qtbot.waitUntil(lambda: "boom" in dialog.status_label.text())


@pytest.mark.ui
def test_save_keeps_other_env_values(dialog, isolated_paths) -> None:
    isolated_paths.env_file.write_text("MONEY_CONSOLE_DEV=1\n", encoding="utf-8")
    dialog._save_and_accept()
    content = isolated_paths.env_file.read_text(encoding="utf-8")
    assert "MONEY_CONSOLE_DEV=1" in content
    assert ENV_KEY in content


@pytest.mark.ui
def test_save_creates_env_file(dialog, isolated_paths) -> None:
    dialog._save_and_accept()
    assert ENV_KEY in isolated_paths.env_file.read_text(encoding="utf-8")


@pytest.fixture
def creation(dialog, monkeypatch) -> dict[str, list]:
    """Replace what needs a server, and record how it is called."""
    calls: dict[str, list] = {"create": [], "migrate": []}

    def create(request, admin, password) -> str:
        calls["create"].append((request, admin, password))
        if password != "buena":
            raise ProvisioningError("Contraseña incorrecta.")
        return "generada%1"

    monkeypatch.setattr(diagnostic_dialog, "create_database", create)
    monkeypatch.setattr(
        diagnostic_dialog, "apply_migrations", lambda url, **_: calls["migrate"].append(url)
    )
    return calls


@pytest.mark.ui
def test_create_the_database(dialog, creation, isolated_paths, qtbot) -> None:
    dialog.show()
    dialog.create_button.click()
    form = dialog.findChild(CreateDatabaseDialog)
    form.submit()
    assert "contraseña" in form.error_label.text()
    assert form.height() >= form.layout().totalHeightForWidth(form.width())
    form.password_edit.setText("mala")
    form.submit()
    qtbot.waitUntil(lambda: form.error_label.text() == "Contraseña incorrecta.")
    assert not isolated_paths.env_file.exists()

    form.password_edit.setText("buena")
    form.submit()
    qtbot.waitUntil(lambda: dialog.result() == dialog.DialogCode.Accepted)
    request, admin, _password = creation["create"][-1]
    assert (request.host, request.port, admin) == ("localhost", 5432, "postgres")
    assert creation["migrate"][0].startswith("postgresql+psycopg://money_console:generada%251@")
    stored = isolated_paths.env_file.read_text(encoding="utf-8")
    assert creation["migrate"][0] in stored
    assert "buena" not in stored


@pytest.mark.ui
def test_the_password_is_not_lost_when_the_tables_fail(
    dialog, creation, isolated_paths, qtbot, monkeypatch
) -> None:
    def fail(*_args, **_kwargs) -> None:
        raise MigrationError("sin espacio")

    monkeypatch.setattr(diagnostic_dialog, "apply_migrations", fail)
    monkeypatch.setattr(diagnostic_dialog.QMessageBox, "critical", lambda *_: None)
    dialog.show()
    dialog.create_button.click()
    form = dialog.findChild(CreateDatabaseDialog)
    form.password_edit.setText("buena")
    form.submit()
    qtbot.waitUntil(lambda: "sin espacio" in dialog.status_label.text())
    assert dialog.isVisible() and dialog.create_button.isEnabled()
    assert "generada%251" in isolated_paths.env_file.read_text(encoding="utf-8")


@pytest.mark.ui
def test_failed_login_suggests_creating_the_database(dialog) -> None:
    dialog._show_diagnostics(
        DatabaseDiagnostics(available=False, message="No se pudo conectar.", can_create=True)
    )
    assert "Crear la base por mí" in dialog.status_label.text()
