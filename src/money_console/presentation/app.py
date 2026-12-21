from __future__ import annotations

import logging
import sys
from collections.abc import Callable

from PySide6.QtWidgets import QApplication, QDialog, QMessageBox

from money_console.bootstrap import AppContext, bootstrap
from money_console.presentation.diagnostic_dialog import DiagnosticDialog
from money_console.presentation.main_window import MainWindow

logger = logging.getLogger(__name__)


def _dispose_engine(context: AppContext) -> None:
    if context.engine is not None:
        context.engine.dispose()


def _is_ready(context: AppContext) -> bool:
    return context.diagnostics.available and not context.diagnostics.pending_migrations


def run_app(
    context: AppContext,
    *,
    bootstrap_fn: Callable[[], AppContext] = bootstrap,
    argv: list[str] | None = None,
) -> int:
    app = QApplication.instance()
    if app is None:
        app = QApplication(sys.argv if argv is None else argv)
    app.setApplicationName("Personal Money Console")
    app.setOrganizationName("money_console")

    current = context
    while not _is_ready(current):
        dialog = DiagnosticDialog(current)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            _dispose_engine(current)
            return 0
        _dispose_engine(current)
        current = bootstrap_fn()
        if not _is_ready(current):
            QMessageBox.warning(
                None,
                "Conexión no disponible",
                f"{current.diagnostics.message}\n\nRevisa la configuración e inténtalo nuevamente.",
            )

    window = MainWindow(current)
    window.show()
    return app.exec()
