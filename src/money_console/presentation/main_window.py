from __future__ import annotations

from PySide6.QtGui import QAction, QKeySequence
from PySide6.QtWidgets import QMainWindow, QMessageBox, QWidget

from money_console.bootstrap import AppContext


class MainWindow(QMainWindow):
    def __init__(
        self,
        context: AppContext | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._context = context
        self.setWindowTitle("Personal Money Console")
        self.resize(900, 600)
        self.setCentralWidget(QWidget(self))
        self._build_menu()

    def _build_menu(self) -> None:
        file_menu = self.menuBar().addMenu("Archivo")
        exit_action = QAction("Salir", self)
        exit_action.setShortcut(QKeySequence.StandardKey.Quit)
        exit_action.triggered.connect(self.close)
        file_menu.addAction(exit_action)

        help_menu = self.menuBar().addMenu("Ayuda")
        about_action = QAction("Acerca de", self)
        about_action.triggered.connect(self._show_about)
        help_menu.addAction(about_action)

    def _show_about(self) -> None:
        QMessageBox.about(
            self,
            "Acerca de Personal Money Console",
            "Personal Money Console\n"
            "Aplicación local y offline-first para la gestión consciente "
            "de finanzas personales.\n\n"
            "Versión 0.1.0 — Fase 0 (base técnica).",
        )
