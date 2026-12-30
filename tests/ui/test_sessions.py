from __future__ import annotations

from dataclasses import replace

import pytest
from PySide6.QtCore import Qt, QTimer
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QDialog

from money_console.application import passwords
from money_console.application.auth_service import AuthService
from money_console.application.user_admin_service import UserAdminService
from money_console.domain.user import Role
from money_console.presentation.idle_monitor import IdleMonitor
from money_console.presentation.login_dialogs import (
    ChangePasswordDialog,
    LockDialog,
    LoginDialog,
    RecoveryCodeDialog,
    SetupDialog,
)
from money_console.presentation.main_window import MainWindow
from money_console.presentation.movement_dialog import MovementLookups
from money_console.presentation.settings_dialog import SettingsDialog
from money_console.presentation.task_runner import TaskRunner
from money_console.presentation.users_page import UsersPage
from tests.unit.application.test_auth_service import FakeUserStore


@pytest.fixture
def auth(monkeypatch) -> AuthService:
    monkeypatch.setattr(passwords, "COST", 2**4)
    return AuthService(FakeUserStore())


@pytest.fixture
def admin(auth):
    return auth.create_first_admin("ana", "clave-segura")[0]


@pytest.mark.ui
def test_setup_needs_both_passwords_to_match(qtbot, auth) -> None:
    dialog = SetupDialog(auth, TaskRunner())
    qtbot.addWidget(dialog)
    dialog.username_edit.setText("ana")
    dialog.password_edit.setText("clave-segura")
    dialog.repeat_edit.setText("otra")
    dialog.submit()
    assert "no coinciden" in dialog.error_label.text()
    dialog.repeat_edit.setText("clave-segura")
    dialog.submit()
    qtbot.waitUntil(lambda: dialog.result() == QDialog.DialogCode.Accepted)
    user, code = dialog.outcome
    assert user.username == "ana"
    assert len(code) == 19


@pytest.mark.ui
def test_recovery_code_must_be_saved_before_going_on(qtbot) -> None:
    dialog = RecoveryCodeDialog("AAAA-BBBB-CCCC-DDDD")
    qtbot.addWidget(dialog)
    dialog.show()
    dialog.reject()
    assert dialog.isVisible()
    assert not dialog.continue_button.isEnabled()
    dialog.saved_check.setChecked(True)
    dialog.continue_button.click()
    assert dialog.result() == QDialog.DialogCode.Accepted


@pytest.mark.ui
def test_wrong_password_keeps_the_login_open(qtbot, auth, admin) -> None:
    dialog = LoginDialog(auth, TaskRunner())
    qtbot.addWidget(dialog)
    dialog.show()
    dialog.username_edit.setText("ana")
    dialog.password_edit.setText("mala")
    dialog.submit()
    qtbot.waitUntil(lambda: "no son correctos" in dialog.error_label.text())
    assert dialog.isVisible()


def _on_lock(action) -> None:
    """Act on the lock window once it is open, since lock() waits for it."""

    def look() -> None:
        dialog = QApplication.activeModalWidget()
        if isinstance(dialog, LockDialog):
            action(dialog)
        else:
            QTimer.singleShot(20, look)

    QTimer.singleShot(20, look)


@pytest.fixture
def session_window(qtbot, context, auth, admin) -> MainWindow:
    window = MainWindow(replace(context, user=admin), auth=auth)
    qtbot.addWidget(window)
    window.show()
    qtbot.waitUntil(lambda: not window.runner.is_busy)
    return window


@pytest.mark.ui
def test_unlocking_shows_again_what_was_open(session_window) -> None:
    seen: list[float] = []

    def unlock(dialog: LockDialog) -> None:
        seen.append(session_window.windowOpacity())
        QTest.keyClick(dialog, Qt.Key.Key_Escape)  # It must not leave the session.
        assert dialog.isVisible()
        dialog.password_edit.setText("clave-segura")
        dialog.submit()

    _on_lock(unlock)
    session_window.lock()

    assert seen == [0.0]
    assert session_window.windowOpacity() == 1.0
    assert session_window.isVisible()
    assert not session_window.signed_out


@pytest.mark.ui
def test_leaving_the_lock_window_signs_out(session_window) -> None:
    _on_lock(lambda dialog: dialog.reject())
    session_window.lock()
    assert session_window.signed_out
    assert not session_window.isVisible()


@pytest.mark.ui
def test_application_locks_only_after_the_time_without_use(qtbot, qapp) -> None:
    now = [0.0]
    monitor = IdleMonitor(qapp, lambda: now[0])
    signals: list[None] = []
    monitor.idle.connect(lambda: signals.append(None))
    monitor.set_minutes(15)
    now[0] = 14 * 60
    monitor.check()
    assert not signals
    now[0] = 15 * 60
    monitor.check()
    assert len(signals) == 1
    monitor.set_minutes(0)
    now[0] = 10_000_000
    monitor.check()
    assert len(signals) == 1
    qapp.removeEventFilter(monitor)


@pytest.fixture
def users(auth, admin) -> UserAdminService:
    return UserAdminService(auth._store, admin)


@pytest.mark.ui
def test_only_an_administrator_has_the_users_section(qtbot, context, auth, admin, users) -> None:
    window = MainWindow(replace(context, user=admin), auth=auth, admin=users)
    qtbot.addWidget(window)
    window.show()
    users.create("beto", "temporal-1", Role.USER)

    window.open_section("Usuarios")
    page = window.page(UsersPage)
    qtbot.waitUntil(lambda: len(page.table.records) == 2)
    page.table.select(admin.id)
    assert not page.toggle_button.isEnabled()  # Not on oneself.
    page.table.select(2)
    assert page.toggle_button.isEnabled()

    normal = MainWindow(replace(context, user=replace(admin, role=Role.USER)), auth=auth)
    qtbot.addWidget(normal)
    assert UsersPage not in normal.sections


@pytest.mark.ui
def test_temporary_password_has_to_be_changed(qtbot, auth, users) -> None:
    users.create("beto", "temporal-1", Role.USER)
    dialog = ChangePasswordDialog(auth, TaskRunner(), "beto", temporary=True)
    qtbot.addWidget(dialog)
    dialog.current_edit.setText("temporal-1")
    dialog.password_edit.setText("solo-mia-123")
    dialog.repeat_edit.setText("solo-mia-123")
    dialog.submit()
    qtbot.waitUntil(lambda: dialog.result() == QDialog.DialogCode.Accepted)
    assert len(dialog.outcome) == 19


@pytest.mark.ui
@pytest.mark.parametrize("role", [Role.ADMIN, Role.USER])
def test_settings_of_the_system_are_only_for_administrators(qtbot, context, admin, role) -> None:
    own = replace(context, user=replace(admin, role=role))
    dialog = SettingsDialog(own, TaskRunner(), None, MovementLookups((), (), ()))
    qtbot.addWidget(dialog)
    dialog.show()
    is_admin = role is Role.ADMIN
    assert dialog.lock_spin.isVisible() is is_admin
    assert dialog.tabs.isTabVisible(dialog.tabs.count() - 1) is is_admin


def test_the_cat_at_the_sign_in_does_not_look_at_the_password(qtbot, monkeypatch) -> None:
    dialog = LoginDialog(None, None)
    qtbot.addWidget(dialog)
    dialog.show()
    qtbot.wait(50)
    cat = dialog.cat
    assert dialog.rect().contains(cat.geometry())
    for button in dialog.buttons.buttons():
        place = button.geometry().translated(dialog.buttons.pos())
        assert not place.intersects(cat.geometry())
    assert not cat.is_hiding
    dialog.password_edit.setText("secreta")
    # Only the active window has the focus, and the tests cannot count on being it.
    monkeypatch.setattr(dialog.password_edit, "hasFocus", lambda: True)
    for _ in range(6):
        cat._advance()
    assert cat.covered == pytest.approx(1)
    cat.grab()
