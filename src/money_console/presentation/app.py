from __future__ import annotations

import logging
import os
import sys
from collections.abc import Callable
from pathlib import Path
from types import TracebackType

from PySide6.QtCore import QLibraryInfo, QLocale, QTranslator
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication, QDialog, QMessageBox

from money_console.bootstrap import AppContext, bootstrap, is_packaged
from money_console.config.settings import SettingsError
from money_console.presentation.diagnostic_dialog import DiagnosticDialog
from money_console.presentation.errors import error_message
from money_console.presentation.main_window import MainWindow

logger = logging.getLogger(__name__)

ICON_FILE = Path(__file__).with_name("assets") / "icon.ico"


def create_application(argv: list[str] | None = None) -> QApplication:
    app = QApplication.instance()
    if app is None:
        app = QApplication(sys.argv if argv is None else argv)
    app.setApplicationName("Personal Money Console")
    app.setOrganizationName("money_console")
    app.setWindowIcon(QIcon(str(ICON_FILE)))

    QLocale.setDefault(QLocale(QLocale.Language.Spanish, QLocale.Country.Chile))
    translator = QTranslator(app)
    translations = QLibraryInfo.path(QLibraryInfo.LibraryPath.TranslationsPath)
    if translator.load("qtbase_es", translations):
        app.installTranslator(translator)
    return app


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


def run_app(
    *,
    bootstrap_fn: Callable[[], AppContext] = bootstrap,
    argv: list[str] | None = None,
) -> int:
    app = create_application(argv)
    sys.excepthook = _handle_uncaught
    try:
        current = bootstrap_fn()
        while not _is_ready(current):
            dialog = DiagnosticDialog(current)
            accepted = dialog.exec() == QDialog.DialogCode.Accepted
            _dispose_engine(current)
            if not accepted:
                return 0
            current = bootstrap_fn()
    except SettingsError as exc:
        QMessageBox.critical(None, "Configuración no válida", error_message(exc))
        return 1

    if is_packaged():
        # PyInstaller points it to a temporary folder, so Matplotlib would index the
        # system fonts again on each start and delay the first chart.
        os.environ["MPLCONFIGDIR"] = str(current.paths.config_dir / "matplotlib")
    try:
        window = MainWindow(current)
        window.show()
        return app.exec()
    finally:
        _dispose_engine(current)
