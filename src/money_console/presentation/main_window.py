from __future__ import annotations

import logging
from collections.abc import Callable

from PySide6.QtCore import QByteArray, Qt, QTimer
from PySide6.QtGui import QAction, QActionGroup, QCloseEvent, QKeySequence, QPalette
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from money_console import __version__
from money_console.application.auth_service import AuthService
from money_console.application.user_admin_service import UserAdminService
from money_console.bootstrap import AppContext, apply_settings
from money_console.config.settings import AppSettings, SettingsError, save_preferences
from money_console.domain.enums import MovementKind
from money_console.presentation.budgets_page import BudgetsPage
from money_console.presentation.dashboard_page import DashboardPage
from money_console.presentation.data_actions import CSV_LABELS, DataActions
from money_console.presentation.goals_page import GoalsPage
from money_console.presentation.help import HelpWindow
from money_console.presentation.icons import section_icon
from money_console.presentation.idle_monitor import IdleMonitor
from money_console.presentation.login_dialogs import ChangePasswordDialog, LockDialog
from money_console.presentation.matrix_effects import Navigation, RgbLine
from money_console.presentation.motion import BusyLine, motion
from money_console.presentation.movement_dialog import MovementLookups
from money_console.presentation.movements_page import MovementsPage
from money_console.presentation.pages import AccountsPage, CategoriesPage, Page, TagsPage
from money_console.presentation.rates_page import RatesPage
from money_console.presentation.reports_page import ReportsPage
from money_console.presentation.review_page import ReviewPage
from money_console.presentation.settings_dialog import SettingsDialog
from money_console.presentation.start_dialog import StartDialog
from money_console.presentation.task_runner import TaskRunner
from money_console.presentation.theme import (
    THEME_LABELS,
    ThemeName,
    Tone,
    ToneLabel,
    active_theme,
    apply_theme,
)
from money_console.presentation.users_page import UsersPage
from money_console.presentation.widgets import show_failure

logger = logging.getLogger(__name__)

NOTICE_MS = 4000
BACKUP_CHECK_MS = 60 * 60 * 1000  # For those who leave the application open for days.
SIDEBAR_WIDTH = 190


class MainWindow(QMainWindow):
    def __init__(
        self,
        context: AppContext,
        parent: QWidget | None = None,
        *,
        auth: AuthService | None = None,
        admin: UserAdminService | None = None,
    ) -> None:
        super().__init__(parent)
        self._context = context
        self._auth = auth
        self._admin = admin
        self._locked = False
        self.signed_out = False
        self.runner = TaskRunner(self)
        self.setWindowTitle("Personal Money Console")
        self.resize(1100, 700)

        self._restore_geometry()

        self.navigation = Navigation(self)
        self.navigation.setSpacing(2)
        self.stack = QStackedWidget(self)
        self.pages: tuple[Page, ...] = ()
        self._create_pages()
        for page in self.pages:
            self.navigation.add_section(page.title, self._captions.get(page, ""))
        self.navigation.currentRowChanged.connect(lambda row: motion().show_page(self.stack, row))
        self.navigation.setCurrentRow(0)

        self.theme_button = QPushButton(self)
        self.theme_button.setToolTip("Cambiar el tema (Ctrl+Shift+T pasa al siguiente)")
        self.rgb_line = RgbLine(self)
        sidebar = QWidget(self)
        sidebar.setObjectName("sidebar")
        sidebar.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        sidebar.setFixedWidth(SIDEBAR_WIDTH)
        sidebar_layout = QVBoxLayout(sidebar)
        sidebar_layout.setContentsMargins(0, 0, 1, 0)  # The border on the right stays visible.
        sidebar_layout.setSpacing(6)
        sidebar_layout.addWidget(self.navigation, 1)
        footer = QHBoxLayout()
        footer.setContentsMargins(8, 0, 9, 8)
        footer.addWidget(self.theme_button)
        sidebar_layout.addLayout(footer)
        body = QHBoxLayout()
        body.setSpacing(0)
        body.addWidget(sidebar)
        self.busy_line = BusyLine(self)
        content = QVBoxLayout()
        content.setSpacing(0)
        content.addWidget(self.busy_line)
        content.addWidget(self.stack, 1)
        body.addLayout(content, 1)
        central = QWidget(self)
        layout = QVBoxLayout(central)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(self.rgb_line)
        layout.addLayout(body, 1)
        self.setCentralWidget(central)

        self.busy_label = QLabel("Trabajando…", self)
        self.busy_label.hide()
        self.statusBar().addPermanentWidget(self.busy_label)
        self.runner.busy_changed.connect(self.busy_line.set_busy)
        self.busy_line.shown.connect(self.busy_label.setVisible)
        self.backup_label = ToneLabel(Tone.WARNING, "Sin respaldo automático", self)
        self.backup_label.setWordWrap(False)
        self.backup_label.hide()
        self.statusBar().addPermanentWidget(self.backup_label)
        self.data_actions = DataActions(context, self.runner, self)
        self.data_actions.notified.connect(self._notify)
        self.data_actions.data_changed.connect(self._reload_page)
        self.data_actions.data_replaced.connect(self._replace_pages)
        self.data_actions.backup_checked.connect(self._show_backup_problem)
        self._backup_timer = QTimer(self)
        self._backup_timer.timeout.connect(self.data_actions.back_up_if_due)
        self._backup_timer.start(BACKUP_CHECK_MS)
        self._build_menu()
        self.idle_monitor = IdleMonitor(self)
        self.idle_monitor.idle.connect(self.lock)
        if auth is not None:
            self.statusBar().addWidget(QLabel(f"Usuario: {context.user.username}", self))
            self._sync_lock()
        self._sync_theme()
        self._sync_animations()
        self.data_actions.back_up_if_due()

    def lock(self) -> None:
        """Hide everything until the password is typed again, keeping what was being written."""
        if self._auth is None or self._locked:
            return
        self._locked = True
        while popup := QApplication.activePopupWidget():
            popup.close()
        # Transparent rather than hidden: hiding a dialog that is waiting would close it.
        covered = [w for w in QApplication.topLevelWidgets() if w.isVisible()]
        for widget in covered:
            widget.setWindowOpacity(0.0)
        dialog = LockDialog(self._auth, self.runner, self._context.user.username)
        unlocked = dialog.exec() == QDialog.DialogCode.Accepted
        dialog.deleteLater()
        self._locked = False
        if not unlocked:
            self.sign_out()
            return
        for widget in covered:
            widget.setWindowOpacity(1.0)
        self.idle_monitor.restart()

    def change_password(self) -> None:
        dialog = ChangePasswordDialog(self._auth, self.runner, self._context.user.username, self)
        dialog.completed.connect(lambda _code: self._notify("Contraseña cambiada"))
        dialog.open()

    def sign_out(self) -> None:
        self.signed_out = True
        self.idle_monitor.set_minutes(0)
        for widget in QApplication.topLevelWidgets():
            if widget is not self and isinstance(widget, QDialog):
                widget.close()
        self.close()
        QApplication.instance().quit()

    def _sync_lock(self) -> None:
        if self._auth is not None:
            self.idle_monitor.set_minutes(self._context.settings.security.lock_minutes)

    def _create_pages(self) -> None:
        context, runner = self._context, self.runner
        self.dashboard_page = DashboardPage(context, runner, self)
        self.movements_page = MovementsPage(context, runner, self)
        self.review_page = ReviewPage(context, runner, self)
        settings_pages: tuple[Page, ...] = (
            CategoriesPage(context, runner, self),
            TagsPage(context, runner, self),
            RatesPage(context, runner, self),
        )
        if self._admin is not None:
            settings_pages += (UsersPage(context, runner, self, self._admin),)
        groups: tuple[tuple[str, tuple[Page, ...]], ...] = (
            ("", (self.dashboard_page,)),
            ("Día a día", (self.movements_page, AccountsPage(context, runner, self))),
            (
                "Planificación",
                (
                    BudgetsPage(context, runner, self),
                    GoalsPage(context, runner, self),
                    self.review_page,
                ),
            ),
            ("Análisis", (ReportsPage(context, runner, self),)),
            ("Configuración", settings_pages),
        )
        self.pages = tuple(page for _caption, pages in groups for page in pages)
        self._captions = {pages[0]: caption for caption, pages in groups if caption}
        for page in self.pages:
            self.stack.addWidget(page)
            page.notified.connect(self._notify)
            page.section_requested.connect(self.open_section)
        dashboard = self.dashboard_page
        dashboard.expense_button.clicked.connect(lambda: self.register(MovementKind.EXPENSE))
        dashboard.income_button.clicked.connect(lambda: self.register(MovementKind.INCOME))
        dashboard.transfer_button.clicked.connect(lambda: self.register_transfer())
        dashboard.review_button.clicked.connect(lambda: self.open_section(self.review_page.title))
        dashboard.start_requested.connect(self.open_start_form)
        dashboard.restore_requested.connect(lambda: self.data_actions.restore_backup())

    def open_section(self, title: str) -> None:
        titles = [page.title for page in self.pages]
        self.navigation.setCurrentRow(titles.index(title))

    def _replace_pages(self) -> None:
        """Start again after restoring a backup: filters and selections hold old ids."""
        old_pages = self.pages
        self._create_pages()
        self.stack.setCurrentWidget(self.dashboard_page)
        for page in old_pages:
            self.stack.removeWidget(page)
            page.deleteLater()
        self.navigation.setCurrentRow(0)

    def _build_menu(self) -> None:
        file_menu = self.menuBar().addMenu("Archivo")
        for title, handler in (
            ("Exportar a CSV", self.data_actions.export_csv),
            ("Importar desde CSV", self.data_actions.import_csv),
        ):
            menu = file_menu.addMenu(title)
            for kind, label in CSV_LABELS.items():
                self._add_action(
                    menu, f"{label}…", None, lambda _checked=False, h=handler, k=kind: h(k)
                )
        file_menu.addSeparator()
        for text, handler in (
            ("Crear respaldo…", self.data_actions.create_backup),
            ("Restaurar respaldo…", self.data_actions.restore_backup),
        ):
            self._add_action(file_menu, text, None, lambda _checked=False, h=handler: h())
        file_menu.addSeparator()
        self._add_action(file_menu, "Ajustes…", "Ctrl+,", self.open_settings)
        file_menu.addSeparator()
        if self._auth is not None:
            self._add_action(file_menu, "Cambiar contraseña…", None, self.change_password)
            self._add_action(file_menu, "Bloquear", "Ctrl+L", self.lock)
            self._add_action(file_menu, "Cerrar sesión", None, self.sign_out)
        self._add_action(file_menu, "Salir", "Ctrl+Q", self.close)

        register_menu = self.menuBar().addMenu("Registrar")
        for text, shortcut, kind in (
            ("Nuevo gasto", "Ctrl+G", MovementKind.EXPENSE),
            ("Nuevo ingreso", "Ctrl+I", MovementKind.INCOME),
            ("Nuevo ajuste", "Ctrl+J", MovementKind.ADJUSTMENT),
        ):
            self._add_action(
                register_menu, text, shortcut, lambda _checked=False, k=kind: self.register(k)
            )

        for text, shortcut, withdrawal in (
            ("Nueva transferencia", "Ctrl+T", False),
            ("Retiro de efectivo", "Ctrl+R", True),
        ):
            self._add_action(
                register_menu,
                text,
                shortcut,
                lambda _checked=False, w=withdrawal: self.register_transfer(withdrawal=w),
            )

        view_menu = self.menuBar().addMenu("Ver")
        for row, page in enumerate(self.pages):
            if page in self._captions:
                view_menu.addSeparator()
            self._add_action(
                view_menu,
                page.title,
                f"Ctrl+{row}" if row < 10 else None,  # There are ten digits.
                lambda _checked=False, r=row: self.navigation.setCurrentRow(r),
            )
        view_menu.addSeparator()
        view_menu.addMenu(self._build_theme_menu())
        self._add_action(view_menu, "Siguiente tema", "Ctrl+Shift+T", self._next_theme)
        view_menu.addSeparator()
        self._add_action(view_menu, "Actualizar", "F5", self._reload_page)

        help_menu = self.menuBar().addMenu("Ayuda")
        self._add_action(help_menu, "Manual de ayuda", "F1", self._open_help)
        help_menu.addSeparator()
        self._add_action(help_menu, "Acerca de", None, self._show_about)

    def _build_theme_menu(self) -> QMenu:
        menu = QMenu("Tema", self)
        group = QActionGroup(menu)
        self.theme_actions: dict[ThemeName, QAction] = {}
        for name, label in THEME_LABELS.items():
            action = QAction(label, group, checkable=True)
            action.triggered.connect(lambda _checked=False, n=name: self.set_theme(n))
            menu.addAction(action)
            self.theme_actions[name] = action
        self.theme_button.setMenu(menu)
        return menu

    def set_theme(self, name: ThemeName) -> None:
        """Change the look at once and remember it for the next start."""
        origin = self.theme_button.mapTo(self, self.theme_button.rect().center())

        def change() -> None:
            apply_theme(QApplication.instance(), name)
            self._sync_theme()

        motion().reveal(self, origin, change)
        self._save_ui(theme=name.value)

    def _next_theme(self) -> None:
        names = list(THEME_LABELS)
        self.set_theme(names[(names.index(active_theme()) + 1) % len(names)])

    def _sync_theme(self) -> None:
        name = active_theme()
        self.theme_actions[name].setChecked(True)
        self.theme_button.setText(f"Tema: {THEME_LABELS[name]}")
        self.rgb_line.sync_theme()
        palette = QApplication.palette()
        normal = palette.color(QPalette.ColorRole.Text)
        selected = palette.color(QPalette.ColorRole.HighlightedText)
        for row in range(self.navigation.count()):
            item = self.navigation.item(row)
            item.setIcon(section_icon(item.text(), normal, selected))

    def _sync_animations(self) -> None:
        enabled = self._context.settings.ui.animations
        motion().set_enabled(enabled)
        for widget in (self.navigation, self.rgb_line):
            widget.animation.set_enabled(enabled)
            widget.update()

    def _save_ui(self, **values: object) -> None:
        """Store preferences whose loss is not worth interrupting the user."""
        try:
            self._context.settings = save_preferences(
                self._context.paths.config_file, self._context.settings, {"ui": values}
            )
        except SettingsError:
            logger.warning("Failed to save UI preferences.", exc_info=True)
            self._notify("No se pudo guardar la preferencia")

    def _restore_geometry(self) -> None:
        """Open where it was closed; Qt moves it back when that screen is gone."""
        saved = self._context.settings.ui.window_geometry
        if saved:
            self.restoreGeometry(QByteArray.fromBase64(saved.encode()))

    def _add_action(
        self, menu: QMenu, text: str, shortcut: str | None, handler: Callable[..., object]
    ) -> None:
        action = QAction(text, self)
        if shortcut:
            action.setShortcut(QKeySequence(shortcut))
        action.triggered.connect(handler)
        menu.addAction(action)

    def _open_help(self) -> None:
        self.pages[self.stack.currentIndex()].open_help()

    def _reload_page(self) -> None:
        self.pages[self.stack.currentIndex()].reload()

    def register(self, kind: MovementKind) -> None:
        self.open_section(self.movements_page.title)
        self.movements_page.register(kind)

    def register_transfer(self, *, withdrawal: bool = False) -> None:
        self.open_section(self.movements_page.title)
        self.movements_page.register_transfer(withdrawal=withdrawal)

    def open_start_form(self) -> None:
        """Ask in one step for what is needed before the first movement."""
        dialog = StartDialog(self._context, self.runner, self)
        dialog.completed.connect(self._finish_start)
        dialog.open()

    def _finish_start(self, settings: AppSettings) -> None:
        apply_settings(self._context, settings)
        self._notify("Todo listo. Registra tu primer ingreso o gasto")
        self._reload_page()

    def open_settings(self) -> None:
        services = self._context.services
        self.runner.run(
            lambda: MovementLookups.load(services),
            self._open_settings_dialog,
            lambda exc: show_failure(self, exc),
            owner=self,
        )

    def closeEvent(self, event: QCloseEvent) -> None:  # noqa: N802
        if self.runner.is_busy:
            self.setCursor(Qt.CursorShape.WaitCursor)
            self.runner.wait()
        for help_window in self.findChildren(HelpWindow):
            help_window.close()  # It would stay on screen, and the application running.
        self._save_ui(window_geometry=self.saveGeometry().toBase64().toStdString())
        super().closeEvent(event)

    def _open_settings_dialog(self, lookups: MovementLookups) -> None:
        dialog = SettingsDialog(self._context, self.runner, self, lookups)
        dialog.completed.connect(self._apply_settings)
        dialog.open()

    def _apply_settings(self, settings: AppSettings) -> None:
        apply_settings(self._context, settings)
        self._sync_animations()
        self._sync_lock()
        self._notify("Ajustes guardados")
        self._reload_page()
        self.data_actions.back_up_if_due()

    def _show_backup_problem(self, reason: str) -> None:
        self.backup_label.setToolTip(reason)
        self.backup_label.setVisible(bool(reason))

    def _notify(self, message: str) -> None:
        self.statusBar().showMessage(message, NOTICE_MS)

    def _show_about(self) -> None:
        QMessageBox.about(
            self,
            "Acerca de Personal Money Console",
            "Personal Money Console\n"
            "Tus finanzas personales con el método Kakeibo, "
            "en tu equipo y sin Internet.\n\n"
            f"Versión {__version__}",
        )
