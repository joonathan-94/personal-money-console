"""Section where an administrator manages who can use the application."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from PySide6.QtWidgets import QHBoxLayout, QLabel, QLineEdit, QPushButton, QWidget

from money_console.application.auth_service import MIN_PASSWORD
from money_console.application.user_admin_service import UserAccount, UserAdminService
from money_console.bootstrap import AppContext
from money_console.domain.user import Role
from money_console.presentation.formatting import InputError
from money_console.presentation.pages import ACCESSES, Page
from money_console.presentation.palettes import Tone
from money_console.presentation.task_runner import TaskRunner
from money_console.presentation.widgets import (
    ChoiceBox,
    Column,
    FormDialog,
    PrimaryButton,
    RecordTable,
    confirm,
)

ROLE_LABELS = {Role.USER: "Usuario", Role.ADMIN: "Administrador"}
TEMPORARY_NOTE = (
    f"Escribe una contraseña temporal de al menos {MIN_PASSWORD} caracteres y entrégala a la "
    "persona. Al entrar deberá elegir la suya y guardar su código de recuperación."
)


def _state(account: UserAccount) -> str:
    if not account.is_active:
        return "Desactivado"
    if account.is_locked:
        return "Bloqueado por intentos"
    if account.must_change_password:
        return "Contraseña temporal"
    return "Activo"


class _TemporaryPasswordDialog(FormDialog):
    help_topic = "usuarios"

    def __init__(self, title: str, runner: TaskRunner, parent: QWidget) -> None:
        super().__init__(title, runner, parent)
        note = QLabel(TEMPORARY_NOTE, self)
        note.setWordWrap(True)
        self.form.addRow(note)

    def _add_password_rows(self) -> None:
        self.password_edit = QLineEdit(self)
        self.repeat_edit = QLineEdit(self)
        for label, edit in (
            ("Contraseña temporal:", self.password_edit),
            ("Repetir contraseña:", self.repeat_edit),
        ):
            edit.setEchoMode(QLineEdit.EchoMode.Password)
            self.form.addRow(label, edit)

    def _password(self) -> str:
        if self.password_edit.text() != self.repeat_edit.text():
            raise InputError("Las contraseñas no coinciden.", self.repeat_edit)
        return self.password_edit.text()


class NewUserDialog(_TemporaryPasswordDialog):
    def __init__(self, admin: UserAdminService, runner: TaskRunner, parent: QWidget) -> None:
        super().__init__("Nuevo usuario", runner, parent)
        self._admin = admin
        self.username_edit = QLineEdit(self)
        self.role_box = ChoiceBox(ROLE_LABELS, self)
        self.form.addRow("Usuario:", self.username_edit)
        self.form.addRow("Rol:", self.role_box)
        self._add_password_rows()

    def build_operation(self) -> Callable[[], Any]:
        username, role, password = (
            self.username_edit.text(),
            self.role_box.value(),
            self._password(),
        )
        return lambda: self._admin.create(username, password, role)


class ResetPasswordDialog(_TemporaryPasswordDialog):
    def __init__(
        self,
        admin: UserAdminService,
        runner: TaskRunner,
        parent: QWidget,
        account: UserAccount,
    ) -> None:
        super().__init__(f"Restablecer contraseña de {account.username}", runner, parent)
        self._admin = admin
        self._user_id = account.id
        self._add_password_rows()

    def build_operation(self) -> Callable[[], Any]:
        password = self._password()
        return lambda: self._admin.reset_password(self._user_id, password)


class UsersPage(Page):
    title = "Usuarios"
    help_topic = "usuarios"
    history_types = ACCESSES

    def __init__(
        self,
        context: AppContext,
        runner: TaskRunner,
        parent: QWidget,
        admin: UserAdminService,
    ) -> None:
        super().__init__(context, runner, parent)
        self._admin = admin
        toolbar = QHBoxLayout()
        self.new_button = PrimaryButton("Nuevo usuario", self)
        self.password_button = QPushButton("Restablecer contraseña", self)
        self.role_button = QPushButton("Hacer administrador", self)
        self.toggle_button = QPushButton("Desactivar", self)
        self.unlock_button = QPushButton("Desbloquear", self)
        for button in (
            self.new_button,
            self.password_button,
            self.role_button,
            self.toggle_button,
            self.unlock_button,
        ):
            toolbar.addWidget(button)
        toolbar.addStretch()
        self.page_layout.addLayout(toolbar)
        note = QLabel(
            "Cada usuario tiene sus propias finanzas y aquí no se muestran. Los usuarios no se "
            "borran: se desactivan.",
            self,
        )
        note.setWordWrap(True)
        self.page_layout.addWidget(note)
        columns = (
            Column("Usuario", lambda a: a.username),
            Column("Rol", lambda a: ROLE_LABELS[a.role]),
            Column(
                "Estado",
                _state,
                color=lambda a: Tone.WARNING if a.is_locked else None,
            ),
        )
        self.table: RecordTable[UserAccount] = RecordTable(
            columns, stretch=0, is_muted=lambda a: not a.is_active, parent=self
        )
        self.page_layout.addWidget(self.table)

        self.new_button.clicked.connect(self._new)
        self.password_button.clicked.connect(self._reset_password)
        self.role_button.clicked.connect(self._change_role)
        self.toggle_button.clicked.connect(self._toggle)
        self.unlock_button.clicked.connect(self._unlock)
        self.table.selection_changed.connect(self._sync_buttons)
        self.table.set_actions(
            self.password_button, self.role_button, self.toggle_button, self.unlock_button
        )
        self._sync_buttons()

    def reload(self) -> None:
        self.load(self._admin.list_all, self.table.set_records)

    def _sync_buttons(self) -> None:
        account = self.table.selected()
        # Nobody changes their own account here.
        other = account is not None and account.id != self._context.user.id
        for button in (self.password_button, self.role_button, self.toggle_button):
            button.setEnabled(other)
        self.unlock_button.setEnabled(other and account.is_locked)
        admin = account is not None and account.role is Role.ADMIN
        self.role_button.setText("Quitar administrador" if admin else "Hacer administrador")
        active = account is None or account.is_active
        self.toggle_button.setText("Desactivar" if active else "Reactivar")

    def _new(self) -> None:
        self.open_form(NewUserDialog(self._admin, self._runner, self), "Usuario creado")

    def _reset_password(self) -> None:
        if account := self.table.selected():
            dialog = ResetPasswordDialog(self._admin, self._runner, self, account)
            self.open_form(dialog, "Contraseña restablecida")

    def _change_role(self) -> None:
        if account := self.table.selected():
            role = Role.USER if account.role is Role.ADMIN else Role.ADMIN
            question = (
                f"¿Dar permisos de administrador a «{account.username}»?\n\n"
                "Podrá gestionar usuarios, incluido el tuyo."
                if role is Role.ADMIN
                else f"¿Quitar los permisos de administrador a «{account.username}»?"
            )
            if confirm(self, "Cambiar rol", question, "Cambiar rol"):
                self._apply(lambda: self._admin.set_role(account.id, role), "Rol cambiado")

    def _toggle(self) -> None:
        if account := self.table.selected():
            active = not account.is_active
            if not active and not confirm(
                self,
                "Desactivar",
                f"¿Desactivar a «{account.username}»?\n\n"
                "No podrá entrar, pero sus datos se conservan.",
                "Desactivar",
            ):
                return
            message = "Usuario reactivado" if active else "Usuario desactivado"
            self._apply(lambda: self._admin.set_active(account.id, active), message)

    def _unlock(self) -> None:
        if account := self.table.selected():
            self._apply(lambda: self._admin.unlock(account.id), "Usuario desbloqueado")

    def _apply(self, operation: Callable[[], None], message: str) -> None:
        def done(_result: object) -> None:
            self.notified.emit(message)
            self.reload()

        self.run(operation, done)
