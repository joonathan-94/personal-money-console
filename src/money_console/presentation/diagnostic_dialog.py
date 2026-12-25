from __future__ import annotations

from pathlib import Path

from PySide6.QtWidgets import (
    QDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)
from sqlalchemy.engine import URL, make_url

from money_console.bootstrap import AppContext, is_packaged, resolve_alembic_script_location
from money_console.infrastructure.database import (
    DatabaseDiagnostics,
    apply_migrations,
    check_database_diagnostics,
    create_engine_from_url,
)
from money_console.presentation.task_runner import TaskRunner
from money_console.presentation.widgets import ERROR_STYLE

ENV_KEY = "MONEY_CONSOLE_DATABASE_URL"
DEFAULT_HOST = "localhost"
DEFAULT_PORT = 5432
DEFAULT_DATABASE = "money_console" if is_packaged() else "money_console_dev"
DEFAULT_USER = "money_console"


def _render_env_line(url: str) -> str:
    return f'{ENV_KEY}="{url}"\n'


def write_database_url(env_file: Path, url: str) -> None:
    env_file.parent.mkdir(parents=True, exist_ok=True)
    env_file.write_text(_render_env_line(url), encoding="utf-8")


def update_env_file(env_file: Path, url: str) -> None:
    lines = env_file.read_text(encoding="utf-8").splitlines(keepends=True)
    replaced = False
    new_lines: list[str] = []
    for line in lines:
        if line.strip().startswith(f"{ENV_KEY}="):
            if not replaced:
                new_lines.append(_render_env_line(url))
                replaced = True
            continue
        new_lines.append(line)
    if not replaced:
        if new_lines and not new_lines[-1].endswith("\n"):
            new_lines[-1] += "\n"
        new_lines.append(_render_env_line(url))
    env_file.write_text("".join(new_lines), encoding="utf-8")


def _diagnose(url: str) -> DatabaseDiagnostics:
    engine = create_engine_from_url(url)
    try:
        return check_database_diagnostics(engine, script_location=resolve_alembic_script_location())
    finally:
        engine.dispose()


class DiagnosticDialog(QDialog):
    def __init__(
        self,
        context: AppContext,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._context = context
        self._runner = TaskRunner(self)
        self._last_diagnostics: DatabaseDiagnostics | None = None
        self.setWindowTitle("Configuración de conexión a PostgreSQL")
        self.setModal(True)
        self.setMinimumWidth(480)
        self._build_ui()
        self._prefill_from_context()
        self._last_diagnostics = context.diagnostics
        self._update_status_from_diagnostics()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        form = QFormLayout()

        self.host_edit = QLineEdit(DEFAULT_HOST, self)
        self.port_spin = QSpinBox(self)
        self.port_spin.setRange(1, 65535)
        self.port_spin.setValue(DEFAULT_PORT)
        self.database_edit = QLineEdit(DEFAULT_DATABASE, self)
        self.user_edit = QLineEdit(DEFAULT_USER, self)
        self.password_edit = QLineEdit(self)
        self.password_edit.setEchoMode(QLineEdit.EchoMode.Password)

        form.addRow("Host:", self.host_edit)
        form.addRow("Puerto:", self.port_spin)
        form.addRow("Base de datos:", self.database_edit)
        form.addRow("Usuario:", self.user_edit)
        form.addRow("Contraseña:", self.password_edit)
        layout.addLayout(form)

        self.status_label = QLabel(
            "Verifica la conexión a PostgreSQL local o guarda una configuración válida.",
            self,
        )
        self.status_label.setWordWrap(True)
        layout.addWidget(self.status_label)

        buttons = QHBoxLayout()
        self.test_button = QPushButton("Probar conexión", self)
        self.apply_migrations_button = QPushButton("Aplicar migraciones", self)
        self.apply_migrations_button.setEnabled(False)
        self.save_button = QPushButton("Guardar y reintentar", self)
        self.save_button.setDefault(True)
        self.exit_button = QPushButton("Salir", self)
        buttons.addWidget(self.test_button)
        buttons.addWidget(self.apply_migrations_button)
        buttons.addWidget(self.save_button)
        buttons.addWidget(self.exit_button)
        layout.addLayout(buttons)

        self.test_button.clicked.connect(self._test_connection)
        self.apply_migrations_button.clicked.connect(self._apply_migrations)
        self.save_button.clicked.connect(self._save_and_accept)
        self.exit_button.clicked.connect(self.reject)

    def _prefill_from_context(self) -> None:
        url_text = (self._context.settings.database_url or "").strip()
        if not url_text:
            return
        try:
            url = make_url(url_text)
        except Exception:
            return
        if url.host:
            self.host_edit.setText(url.host)
        if url.port:
            self.port_spin.setValue(int(url.port))
        if url.database:
            self.database_edit.setText(url.database)
        if url.username:
            self.user_edit.setText(url.username)
        if url.password is not None:
            self.password_edit.setText(str(url.password))

    def _build_url(self) -> str:
        host = self.host_edit.text().strip()
        database = self.database_edit.text().strip()
        user = self.user_edit.text().strip()
        password = self.password_edit.text()
        if not host or not database or not user:
            raise ValueError("Host, base de datos y usuario son obligatorios.")
        return URL.create(
            drivername="postgresql+psycopg",
            username=user,
            password=password or None,
            host=host,
            port=int(self.port_spin.value()),
            database=database,
        ).render_as_string(hide_password=False)

    def _set_status(self, text: str, *, error: bool = False) -> None:
        self.status_label.setText(text)
        self.status_label.setStyleSheet(ERROR_STYLE if error else "")

    def _update_status_from_diagnostics(self) -> None:
        diagnostics = self._last_diagnostics
        if diagnostics is None:
            return
        if diagnostics.available and not diagnostics.pending_migrations:
            self._set_status(diagnostics.message)
            self.apply_migrations_button.setEnabled(False)
            return
        if diagnostics.available and diagnostics.pending_migrations:
            text = diagnostics.message
            if diagnostics.alembic_current or diagnostics.alembic_head:
                text += (
                    f"\nVersión actual: {diagnostics.alembic_current or 'ninguna'}; "
                    f"última: {diagnostics.alembic_head or 'desconocido'}."
                )
            self._set_status(text)
            self.apply_migrations_button.setEnabled(True)
            return
        details = f"\n{diagnostics.details}" if diagnostics.details else ""
        self._set_status(f"{diagnostics.message}{details}", error=True)
        self.apply_migrations_button.setEnabled(False)

    def _test_connection(self) -> None:
        try:
            url = self._build_url()
        except ValueError as exc:
            self._set_status(str(exc), error=True)
            return
        self._set_busy(True, "Probando la conexión…")
        self._runner.run(
            lambda: _diagnose(url), self._show_diagnostics, self._show_check_failure, owner=self
        )

    def _apply_migrations(self) -> None:
        try:
            url = self._build_url()
        except ValueError as exc:
            self._set_status(str(exc), error=True)
            return
        self._set_busy(True, "Aplicando migraciones…")
        self._runner.run(
            lambda: apply_migrations(url, script_location=resolve_alembic_script_location()),
            self._finish_migrations,
            self._show_migration_failure,
            owner=self,
        )

    def _show_diagnostics(self, diagnostics: DatabaseDiagnostics) -> None:
        self._set_busy(False)
        self._last_diagnostics = diagnostics
        self._update_status_from_diagnostics()

    def _show_check_failure(self, exc: Exception) -> None:
        self._show_diagnostics(
            DatabaseDiagnostics(
                available=False,
                message="No se pudo conectar a PostgreSQL.",
                details=str(exc),
            )
        )

    def _finish_migrations(self, _result: object) -> None:
        self._set_busy(False)
        QMessageBox.information(self, "Migraciones", "Migraciones aplicadas correctamente.")
        self._test_connection()

    def _show_migration_failure(self, exc: Exception) -> None:
        self._set_busy(False)
        self._set_status(str(exc), error=True)
        QMessageBox.critical(self, "Migraciones", str(exc))

    def _set_busy(self, busy: bool, status: str = "") -> None:
        for button in (self.test_button, self.save_button, self.exit_button):
            button.setEnabled(not busy)
        self.apply_migrations_button.setEnabled(False)
        if busy:
            self._set_status(status)

    def reject(self) -> None:
        if not self._runner.is_busy:
            super().reject()

    def _save_and_accept(self) -> None:
        try:
            url = self._build_url()
        except ValueError as exc:
            QMessageBox.warning(self, "Configuración", str(exc))
            return
        user_env = self._context.paths.env_file
        if user_env.is_file():
            update_env_file(user_env, url)
        else:
            write_database_url(user_env, url)
        cwd_env = Path.cwd() / ".env"
        if cwd_env.is_file():
            update_env_file(cwd_env, url)
        self.accept()
