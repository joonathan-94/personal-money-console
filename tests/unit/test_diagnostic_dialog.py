from __future__ import annotations

import pytest

from money_console.bootstrap import bootstrap
from money_console.infrastructure.database import DatabaseDiagnostics
from money_console.presentation import diagnostic_dialog
from money_console.presentation.diagnostic_dialog import ENV_KEY, DiagnosticDialog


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
