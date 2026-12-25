"""Menu actions that take data in and out of the application."""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtGui import QCloseEvent
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QHeaderView,
    QLabel,
    QMessageBox,
    QProgressBar,
    QVBoxLayout,
    QWidget,
)

from money_console.application import AppServices
from money_console.application.backup_service import BackupInfo, RestoredBackup
from money_console.application.csv_service import CsvKind, ImportSummary, RowIssue
from money_console.bootstrap import AppContext, apply_settings
from money_console.config.settings import AppSettings, SettingsError, save_preferences
from money_console.infrastructure.files import read_text_file, write_text_file
from money_console.presentation.file_dialogs import (
    Folder,
    choose_open_path,
    choose_save_path,
    remember_folder,
)
from money_console.presentation.task_runner import TaskRunner
from money_console.presentation.theme import Tone
from money_console.presentation.widgets import (
    Column,
    FormDialog,
    RecordTable,
    confirm,
    show_failure,
)

logger = logging.getLogger(__name__)

CSV_LABELS = {
    CsvKind.MOVEMENTS: "Movimientos",
    CsvKind.ACCOUNTS: "Cuentas",
    CsvKind.CATEGORIES: "Categorías",
}
# Excel only recognizes UTF-8 in CSV files with a byte order mark, and saves them back
# with the Windows encoding.
CSV_WRITE_ENCODING = "utf-8-sig"
CSV_READ_ENCODINGS = ("utf-8-sig", "cp1252")
BACKUP_COUNTS = (
    ("accounts", "Cuentas"),
    ("categories", "Categorías"),
    ("movements", "Movimientos"),
    ("budgets", "Presupuestos"),
    ("savings_goals", "Metas"),
    ("kakeibo_reviews", "Revisiones"),
)
# Sizing thousands of rows would freeze the dialog.
MAX_SHOWN_ISSUES = 500
PRIVACY_NOTICE = "Contiene datos financieros: guárdalo en un lugar seguro."


@dataclass(frozen=True, slots=True)
class _RestoreOutcome:
    settings: AppSettings
    safety_copy: Path
    preferences_saved: bool


class BusyDialog(QDialog):
    """Blocks the window while its data is being replaced; it cannot be dismissed."""

    def __init__(self, text: str, parent: QWidget) -> None:
        super().__init__(parent)
        self.setWindowTitle("Personal Money Console")
        self.setWindowModality(Qt.WindowModality.WindowModal)
        self.setMinimumWidth(320)
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel(text, self))
        progress = QProgressBar(self)
        progress.setRange(0, 0)
        layout.addWidget(progress)

    def reject(self) -> None:
        """Ignore the Escape key."""

    def closeEvent(self, event: QCloseEvent) -> None:  # noqa: N802
        event.ignore()

    def finish(self) -> None:
        self.done(QDialog.DialogCode.Accepted)
        self.deleteLater()


class ImportDialog(FormDialog):
    """Shows what a CSV file would add and which rows stay out before importing it."""

    def __init__(
        self,
        services: AppServices,
        runner: TaskRunner,
        parent: QWidget,
        text: str,
        summary: ImportSummary,
    ) -> None:
        super().__init__(
            f"Importar {CSV_LABELS[summary.kind].lower()}", runner, parent, accept_text="Importar"
        )
        self._services = services
        self._text = text
        self._summary = summary
        self.summary_label = QLabel(self._describe(summary), self)
        self.summary_label.setWordWrap(True)
        self.form.addRow(self.summary_label)
        self.table: RecordTable[RowIssue] = RecordTable(
            (
                Column("Fila", lambda issue: str(issue.row), numeric=True),
                Column(
                    "Resultado",
                    lambda issue: "Error" if issue.is_error else "Omitida",
                    color=lambda issue: Tone.NEGATIVE if issue.is_error else None,
                ),
                Column("Motivo", lambda issue: issue.message),
            ),
            stretch=2,
            parent=self,
        )
        # Errors first: they are what the user has to fix.
        ordered = sorted(summary.issues, key=lambda issue: (not issue.is_error, issue.row))
        self.table.set_records(ordered[:MAX_SHOWN_ISSUES])
        self.table.setWordWrap(True)
        if summary.issues:
            self.form.addRow(self.table)
            self.resize(760, 420)
            self.table.verticalHeader().setSectionResizeMode(
                QHeaderView.ResizeMode.ResizeToContents
            )
        else:
            self.table.hide()
        self.accept_button = self.buttons.button(QDialogButtonBox.StandardButton.Save)
        if summary.errors or not summary.new:
            self.accept_button.hide()
            self.buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("Cerrar")

    @staticmethod
    def _describe(summary: ImportSummary) -> str:
        skipped = f" Filas omitidas: {summary.skipped}." if summary.skipped else ""
        if len(summary.issues) > MAX_SHOWN_ISSUES:
            skipped += f" Se muestran las primeras {MAX_SHOWN_ISSUES}."
        if summary.errors:
            return (
                f"Filas con errores: {summary.errors}. Corrígelas en el archivo y vuelve a "
                f"importarlo; mientras tanto no se importará nada.{skipped}"
            )
        if not summary.new:
            return f"El archivo no tiene filas nuevas.{skipped}"
        return f"Filas nuevas: {summary.new}.{skipped} Lo que ya existe no se modifica."

    def build_operation(self) -> Callable[[], Any]:
        services, kind, text = self._services, self._summary.kind, self._text
        return lambda: services.csv.import_text(kind, text)


class DataActions(QObject):
    """`data_changed` follows an import; `data_replaced`, the restoration of a backup."""

    notified = Signal(str)
    data_changed = Signal()
    data_replaced = Signal()

    def __init__(self, context: AppContext, runner: TaskRunner, window: QWidget) -> None:
        super().__init__(window)
        self._context = context
        self._runner = runner
        self._window = window

    def export_csv(self, kind: CsvKind) -> None:
        services = self._context.services
        self._save_file(
            f"Exportar {CSV_LABELS[kind].lower()}",
            f"{kind.value}_{datetime.now():%Y-%m-%d}",
            {".csv": "Planilla CSV"},
            Folder.EXPORTS,
            lambda: services.csv.export(kind),
            f"{CSV_LABELS[kind]}: archivo exportado. {PRIVACY_NOTICE}",
            CSV_WRITE_ENCODING,
        )

    def create_backup(self) -> None:
        services = self._context.services
        self._save_file(
            "Crear respaldo",
            f"respaldo_{datetime.now():%Y-%m-%d_%H%M}",
            {".json": "Respaldo JSON"},
            Folder.BACKUPS,
            services.backups.create,
            f"Respaldo creado. {PRIVACY_NOTICE}",
        )

    def import_csv(self, kind: CsvKind) -> None:
        title = f"Importar {CSV_LABELS[kind].lower()}"
        path = choose_open_path(
            self._window, title, "Planilla CSV (*.csv)", self._context.settings, Folder.EXPORTS
        )
        if path is None:
            return
        services = self._context.services

        def preview() -> tuple[str, ImportSummary]:
            text = read_text_file(path, encodings=CSV_READ_ENCODINGS)
            return text, services.csv.preview(kind, text)

        def show(result: tuple[str, ImportSummary]) -> None:
            dialog = ImportDialog(services, self._runner, self._window, *result)
            dialog.completed.connect(self._finish_import)
            dialog.open()

        self._run(preview, show)

    def restore_backup(self) -> None:
        path = choose_open_path(
            self._window,
            "Restaurar respaldo",
            "Respaldo JSON (*.json)",
            self._context.settings,
            Folder.BACKUPS,
        )
        if path is None:
            return
        services = self._context.services

        def inspect() -> tuple[str, BackupInfo]:
            text = read_text_file(path)
            return text, services.backups.inspect(text)

        self._run(inspect, lambda result: self._confirm_restore(*result))

    def _confirm_restore(self, text: str, info: BackupInfo) -> None:
        counts = " · ".join(f"{noun}: {info.counts[table]}" for table, noun in BACKUP_COUNTS)
        question = (
            f"Respaldo del {info.exported_at.astimezone():%d-%m-%Y %H:%M} "
            f"(versión {info.app_version})\n{counts}\n\n"
            "Restaurarlo reemplaza TODOS los datos actuales por los del respaldo. "
            "Antes se guardará una copia de seguridad de lo que tienes ahora."
        )
        if not confirm(self._window, "Restaurar respaldo", question, "Reemplazar mis datos"):
            return

        busy = BusyDialog("Restaurando el respaldo…", self._window)
        busy.open()

        def finish(outcome: _RestoreOutcome) -> None:
            busy.finish()
            self._finish_restore(outcome)

        def fail(exc: Exception) -> None:
            busy.finish()
            show_failure(self._window, exc)

        self._runner.run(self._restoring(text), finish, fail, owner=self)

    def _restoring(self, text: str) -> Callable[[], _RestoreOutcome]:
        services, settings = self._context.services, self._context.settings
        paths = self._context.paths
        safety_copy = paths.backup_dir / f"seguridad_{datetime.now():%Y-%m-%d_%H%M%S}.json"

        def restore() -> _RestoreOutcome:
            restored = services.backups.restore(
                text, lambda current: write_text_file(safety_copy, current, create_folder=True)
            )
            logger.info("Backup restored; previous data saved in %s", safety_copy.name)
            try:
                updated = save_preferences(
                    paths.config_file, settings, _new_defaults(settings, restored)
                )
            except SettingsError:
                logger.warning("Preferences could not be updated after restoring a backup")
                return _RestoreOutcome(settings, safety_copy, preferences_saved=False)
            return _RestoreOutcome(updated, safety_copy, preferences_saved=True)

        return restore

    def _finish_restore(self, outcome: _RestoreOutcome) -> None:
        apply_settings(self._context, outcome.settings)
        self.data_replaced.emit()
        message = (
            "Los datos se reemplazaron por los del respaldo.\n\n"
            f"La copia de seguridad de los datos anteriores está en:\n{outcome.safety_copy}"
        )
        if not outcome.preferences_saved:
            message += (
                "\n\nNo se pudieron actualizar las preferencias: revisa la cuenta y la "
                "categoría de registro rápido en Ajustes."
            )
        QMessageBox.information(self._window, "Respaldo restaurado", message)

    def _finish_import(self, summary: ImportSummary) -> None:
        self.notified.emit(f"{CSV_LABELS[summary.kind]}: {summary.new} filas importadas")
        self.data_changed.emit()

    def _save_file(
        self,
        title: str,
        name: str,
        formats: dict[str, str],
        folder: Folder,
        render: Callable[[], str],
        message: str,
        encoding: str = "utf-8",
    ) -> None:
        settings, config_file = self._context.settings, self._context.paths.config_file
        path = choose_save_path(self._window, title, name, formats, settings, folder)
        if path is None:
            return

        def save() -> AppSettings:
            write_text_file(path, render(), encoding=encoding)
            return remember_folder(config_file, settings, folder, path)

        def finish(updated: AppSettings) -> None:
            apply_settings(self._context, updated)
            self.notified.emit(message)

        self._run(save, finish)

    def _run(self, operation: Callable[[], Any], on_success: Callable[[Any], None]) -> None:
        self._runner.run(
            operation, on_success, lambda exc: show_failure(self._window, exc), owner=self
        )


def _new_defaults(settings: AppSettings, restored: RestoredBackup) -> dict[str, Any]:
    """Point the quick entry defaults to the same account and category as before."""
    return {
        "ui": {
            "default_account_id": restored.account_ids.get(settings.ui.default_account_id),
            "default_category_id": restored.category_ids.get(settings.ui.default_category_id),
        }
    }
