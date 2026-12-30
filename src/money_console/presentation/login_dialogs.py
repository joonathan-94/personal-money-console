"""Windows to create the administrator, sign in, recover the password and unlock."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtGui import QCloseEvent, QGuiApplication, QKeyEvent, QResizeEvent
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from money_console.application.auth_service import MIN_PASSWORD, AuthService
from money_console.presentation.cat_companions import PeekingCat
from money_console.presentation.formatting import InputError
from money_console.presentation.help import add_help_key, open_help
from money_console.presentation.task_runner import TaskRunner
from money_console.presentation.theme import set_text_factor
from money_console.presentation.widgets import FormDialog, make_primary

APP_NAME = "Personal Money Console"


class _AuthForm(FormDialog):
    """Common parts of these windows; the outcome of the operation stays in `outcome`."""

    help_topic = "acceso"

    def __init__(
        self,
        title: str,
        runner: TaskRunner,
        parent: QWidget | None,
        *,
        accept_text: str,
        cancel_text: str,
        intro: str = "",
    ) -> None:
        super().__init__(title, runner, parent, accept_text=accept_text)
        # The caller reads the result after exec(), so the window must outlive it.
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, False)
        self.outcome: Any = None
        self.completed.connect(self._keep)
        self.buttons.button(QDialogButtonBox.StandardButton.Cancel).setText(cancel_text)
        # These windows appear before the menu, which is where people look for the manual.
        help_button = self.buttons.addButton("Ayuda", QDialogButtonBox.ButtonRole.HelpRole)
        help_button.setToolTip("Sobre la contraseña y el bloqueo (F1)")
        help_button.clicked.connect(lambda: open_help(self, self.help_topic))
        if intro:
            label = QLabel(intro, self)
            label.setWordWrap(True)
            self.form.addRow(label)

    def _keep(self, outcome: object) -> None:
        self.outcome = outcome

    def _line(self, label: str, *, secret: bool = False) -> QLineEdit:
        edit = QLineEdit(self)
        if secret:
            edit.setEchoMode(QLineEdit.EchoMode.Password)
        self.form.addRow(label, edit)
        return edit


def _repeated(first: QLineEdit, second: QLineEdit) -> str:
    if first.text() != second.text():
        raise InputError("Las contraseñas no coinciden.", second)
    return first.text()


class SetupDialog(_AuthForm):
    """First start: the person who installs becomes the administrator."""

    def __init__(self, auth: AuthService, runner: TaskRunner) -> None:
        super().__init__(
            f"Crear el administrador · {APP_NAME}",
            runner,
            None,
            accept_text="Crear",
            cancel_text="Salir",
            intro="Elige tu usuario y una contraseña para entrar a la aplicación. "
            f"La contraseña necesita al menos {MIN_PASSWORD} caracteres. "
            "Si ya tenías datos, se conservan y quedan en este usuario.",
        )
        self._auth = auth
        self.username_edit = self._line("Usuario:")
        self.password_edit = self._line("Contraseña:", secret=True)
        self.repeat_edit = self._line("Repetir contraseña:", secret=True)

    def build_operation(self) -> Callable[[], Any]:
        username = self.username_edit.text()
        password = _repeated(self.password_edit, self.repeat_edit)
        return lambda: self._auth.create_first_admin(username, password)


class LoginDialog(_AuthForm):
    def __init__(self, auth: AuthService, runner: TaskRunner) -> None:
        super().__init__(
            f"Iniciar sesión · {APP_NAME}",
            runner,
            None,
            accept_text="Entrar",
            cancel_text="Salir",
        )
        self._auth = auth
        self._runner_for_recovery = runner
        self.username_edit = self._line("Usuario:")
        self.password_edit = self._line("Contraseña:", secret=True)
        self.forgot_button = QPushButton("Olvidé mi contraseña", self)
        self.forgot_button.setFlat(True)
        self.forgot_button.setAutoDefault(False)
        self.forgot_button.clicked.connect(self._recover)
        self.form.addRow("", self.forgot_button)
        self.cat = PeekingCat(self, self.password_edit)

    def resizeEvent(self, event: QResizeEvent) -> None:  # noqa: N802
        super().resizeEvent(event)
        # In the free corner at the left of the buttons, out of everything's way.
        margin = self.layout().contentsMargins().left()
        middle = self.buttons.geometry().center().y()
        self.cat.move(margin, middle - self.cat.height() // 2)

    def build_operation(self) -> Callable[[], Any]:
        username, password = self.username_edit.text(), self.password_edit.text()
        if not username.strip() or not password:
            missing = self.password_edit if username.strip() else self.username_edit
            raise InputError("Escribe tu usuario y tu contraseña.", missing)
        return lambda: self._auth.sign_in(username, password)

    def _recover(self) -> None:
        dialog = RecoverDialog(
            self._auth, self._runner_for_recovery, self, self.username_edit.text()
        )
        if dialog.exec() == QDialog.DialogCode.Accepted:
            RecoveryCodeDialog(dialog.outcome, self).exec()
            self.password_edit.clear()
            self.password_edit.setFocus()


class RecoverDialog(_AuthForm):
    def __init__(
        self, auth: AuthService, runner: TaskRunner, parent: QWidget, username: str
    ) -> None:
        super().__init__(
            "Recuperar contraseña",
            runner,
            parent,
            accept_text="Cambiar contraseña",
            cancel_text="Cancelar",
            intro="Escribe el código de recuperación que guardaste y una contraseña nueva.",
        )
        self._auth = auth
        self.username_edit = self._line("Usuario:")
        self.username_edit.setText(username)
        self.code_edit = self._line("Código:")
        self.password_edit = self._line("Contraseña nueva:", secret=True)
        self.repeat_edit = self._line("Repetir contraseña:", secret=True)
        if username:
            self.code_edit.setFocus()

    def build_operation(self) -> Callable[[], Any]:
        username, code = self.username_edit.text(), self.code_edit.text()
        password = _repeated(self.password_edit, self.repeat_edit)
        return lambda: self._auth.recover(username, code, password)


class ChangePasswordDialog(_AuthForm):
    """Change one's own password; with `temporary`, it cannot be put off."""

    def __init__(
        self,
        auth: AuthService,
        runner: TaskRunner,
        username: str,
        parent: QWidget | None = None,
        *,
        temporary: bool = False,
    ) -> None:
        super().__init__(
            f"Cambiar contraseña · {APP_NAME}",
            runner,
            parent,
            accept_text="Cambiar contraseña",
            cancel_text="Salir" if temporary else "Cancelar",
            intro="Tu contraseña es temporal: elige una tuya para continuar." if temporary else "",
        )
        self._auth = auth
        self._username = username
        self.current_edit = self._line(
            "Contraseña temporal:" if temporary else "Contraseña actual:", secret=True
        )
        self.password_edit = self._line("Contraseña nueva:", secret=True)
        self.repeat_edit = self._line("Repetir contraseña:", secret=True)

    def build_operation(self) -> Callable[[], Any]:
        current = self.current_edit.text()
        password = _repeated(self.password_edit, self.repeat_edit)
        return lambda: self._auth.change_password(self._username, current, password)


class LockDialog(_AuthForm):
    """Accepted to unlock; rejected (the button or closing the window) to sign out."""

    def __init__(self, auth: AuthService, runner: TaskRunner, username: str) -> None:
        super().__init__(
            f"Bloqueado · {APP_NAME}",
            runner,
            None,
            accept_text="Desbloquear",
            cancel_text="Cerrar sesión",
            intro=f"La sesión de {username} está bloqueada. Lo que estabas haciendo sigue "
            "igual. Si cierras la sesión, se descarta lo que no hayas guardado.",
        )
        self.setWindowModality(Qt.WindowModality.ApplicationModal)
        self._auth = auth
        self._username = username
        self.password_edit = self._line("Contraseña:", secret=True)

    def build_operation(self) -> Callable[[], Any]:
        password = self.password_edit.text()
        if not password:
            raise InputError("Escribe tu contraseña.", self.password_edit)
        return lambda: self._auth.sign_in(self._username, password)

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802
        if event.key() != Qt.Key.Key_Escape:  # Escape by habit must not discard the work.
            super().keyPressEvent(event)


class RecoveryCodeDialog(QDialog):
    """Shows a new recovery code once, and asks to confirm that it was written down."""

    help_topic = "acceso"

    def __init__(self, code: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(f"Código de recuperación · {APP_NAME}")
        self.setMinimumWidth(420)
        add_help_key(self)
        layout = QVBoxLayout(self)
        layout.setSpacing(12)
        intro = QLabel(
            "Si olvidas tu contraseña, solo podrás entrar con este código. Anótalo y guárdalo "
            "fuera de este equipo: no se volverá a mostrar.",
            self,
        )
        intro.setWordWrap(True)
        layout.addWidget(intro)
        self.code_edit = QLineEdit(code, self)
        self.code_edit.setReadOnly(True)
        self.code_edit.setAlignment(Qt.AlignmentFlag.AlignCenter)
        set_text_factor(self.code_edit, 1.5)
        layout.addWidget(self.code_edit)
        copy_button = QPushButton("Copiar", self)
        copy_button.setAutoDefault(False)
        copy_button.clicked.connect(lambda: QGuiApplication.clipboard().setText(code))
        layout.addWidget(copy_button)
        self.saved_check = QCheckBox("Ya lo guardé", self)
        layout.addWidget(self.saved_check)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok, self)
        self.continue_button = buttons.button(QDialogButtonBox.StandardButton.Ok)
        make_primary(self.continue_button)
        self.continue_button.setText("Continuar")
        self.continue_button.setEnabled(False)
        self.saved_check.toggled.connect(self.continue_button.setEnabled)
        buttons.accepted.connect(self.accept)
        layout.addWidget(buttons)

    def reject(self) -> None:
        if self.saved_check.isChecked():
            super().reject()

    def closeEvent(self, event: QCloseEvent) -> None:  # noqa: N802
        if not self.saved_check.isChecked():
            event.ignore()
