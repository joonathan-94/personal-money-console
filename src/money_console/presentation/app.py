from __future__ import annotations

import logging
import sys
from collections.abc import Callable
from dataclasses import replace
from types import TracebackType

from PySide6.QtWidgets import QApplication, QDialog, QMessageBox

from money_console.application.auth_service import AuthService
from money_console.application.errors import ApplicationError
from money_console.application.user_admin_service import UserAdminService
from money_console.bootstrap import (
    AppContext,
    bootstrap,
    open_session,
    resolve_alembic_script_location,
)
from money_console.config.settings import SettingsError
from money_console.domain.user import Role, User
from money_console.infrastructure.user_store import SqlUserStore
from money_console.presentation.diagnostic_dialog import DiagnosticDialog
from money_console.presentation.errors import error_message
from money_console.presentation.login_dialogs import (
    ChangePasswordDialog,
    LoginDialog,
    RecoveryCodeDialog,
    SetupDialog,
)
from money_console.presentation.main_window import MainWindow
from money_console.presentation.startup import Splash, create_application
from money_console.presentation.task_runner import TaskRunner
from money_console.presentation.theme import apply_preferences

logger = logging.getLogger(__name__)


def _handle_uncaught(
    exc_type: type[BaseException], exc: BaseException, traceback: TracebackType | None
) -> None:
    if issubclass(exc_type, KeyboardInterrupt):
        sys.__excepthook__(exc_type, exc, traceback)
        return
    QMessageBox.critical(None, "Error inesperado", error_message(exc))


def _dispose_engine(context: AppContext) -> None:
    if context.engine is not None:
        context.engine.dispose()


def _is_ready(context: AppContext) -> bool:
    return context.diagnostics.available and not context.diagnostics.pending_migrations


def _sign_in(auth: AuthService) -> User | None:
    """Return who may enter, or None when the person leaves."""
    runner = TaskRunner()
    if auth.needs_setup():
        setup = SetupDialog(auth, runner)
        if setup.exec() != QDialog.DialogCode.Accepted:
            return None
        user, code = setup.outcome
        RecoveryCodeDialog(code).exec()
        return user
    login = LoginDialog(auth, runner)
    if login.exec() != QDialog.DialogCode.Accepted:
        return None
    user = login.outcome
    if not user.must_change_password:
        return user
    change = ChangePasswordDialog(auth, runner, user.username, temporary=True)
    if change.exec() != QDialog.DialogCode.Accepted:
        return None
    RecoveryCodeDialog(change.outcome).exec()
    return replace(user, must_change_password=False)


def _keep_saved_settings(current: AppContext, session: AppContext) -> None:
    """Carry over what was saved during a session, without the preferences of its user."""
    if session.paths.system_config_file is None:
        current.settings = session.settings
    else:
        system = {name: getattr(session.settings, name) for name in ("network", "security")}
        current.settings = current.settings.model_copy(update=system)


def _run_sessions(app: QApplication, current: AppContext, splash: Splash) -> int:
    """Open the main window of whoever signs in, again after each sign out."""
    if current.engine is None:
        window = MainWindow(current)
        splash.leave()
        window.show()
        return app.exec()
    store = SqlUserStore(current.engine, script_location=resolve_alembic_script_location())
    auth = AuthService(store)
    while True:
        splash.leave()
        try:
            user = _sign_in(auth)
        except ApplicationError as exc:
            QMessageBox.critical(None, "No se pudo iniciar sesión", error_message(exc))
            return 1
        if user is None:
            return 0
        session = open_session(current, user)
        try:
            apply_preferences(app, session.settings.ui.model_dump())
            splash.say("Preparando tu espacio…")
            admin = UserAdminService(store, user) if user.role is Role.ADMIN else None
            window = MainWindow(session, auth=auth, admin=admin)
            window.show()
            splash.leave()
            code = app.exec()
            _keep_saved_settings(current, session)
            apply_preferences(app, current.settings.ui.model_dump())
            signed_out = window.signed_out
            window.deleteLater()
        finally:
            _dispose_engine(session)
        if not signed_out:
            return code


def run_app(
    *,
    bootstrap_fn: Callable[[], AppContext] = bootstrap,
    argv: list[str] | None = None,
    splash: Splash | None = None,
) -> int:
    app = QApplication.instance() or create_application(argv)
    splash = splash or Splash()

    def connect() -> AppContext:
        return splash.wait_for(bootstrap_fn, "Conectando con tus datos…")

    sys.excepthook = _handle_uncaught
    try:
        current = connect()
        apply_preferences(app, current.settings.ui.model_dump())
        while not _is_ready(current):
            splash.leave()
            dialog = DiagnosticDialog(current)
            accepted = dialog.exec() == QDialog.DialogCode.Accepted
            _dispose_engine(current)
            if not accepted:
                return 0
            current = connect()
    except SettingsError as exc:
        splash.leave()
        QMessageBox.critical(None, "Configuración no válida", error_message(exc))
        return 1

    try:
        return _run_sessions(app, current, splash)
    finally:
        _dispose_engine(current)
