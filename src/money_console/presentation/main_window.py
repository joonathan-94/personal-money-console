from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import replace

from PySide6.QtCore import QByteArray, QSize, Qt, QTimer
from PySide6.QtGui import QAction, QActionGroup, QCloseEvent, QKeySequence, QPalette
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPushButton,
    QScrollArea,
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
from money_console.presentation.activity_dialog import ActivityDialog
from money_console.presentation.budgets_page import BudgetsPage
from money_console.presentation.code_rain import CodeRain
from money_console.presentation.dashboard_page import DashboardPage
from money_console.presentation.data_actions import CSV_LABELS, DataActions
from money_console.presentation.goals_page import GoalsPage
from money_console.presentation.help import HelpWindow
from money_console.presentation.icons import section_icon
from money_console.presentation.idle_monitor import IdleMonitor
from money_console.presentation.login_dialogs import ChangePasswordDialog, LockDialog
from money_console.presentation.matrix_effects import Animation, Navigation, RgbLine
from money_console.presentation.month_shadows import MonthShadows
from money_console.presentation.motion import BusyLine, motion
from money_console.presentation.movement_dialog import MovementLookups
from money_console.presentation.movements_page import MovementsPage
from money_console.presentation.pages import (
    ACCESSES,
    AccountsPage,
    CategoriesPage,
    Page,
    TagsPage,
)
from money_console.presentation.palettes import (
    TEXT_SIZE_LABELS,
    THEME_LABELS,
    TextSize,
    ThemeName,
    Tone,
    Vision,
)
from money_console.presentation.plan_page import PlanPage
from money_console.presentation.rates_page import RatesPage
from money_console.presentation.recurring_page import RecurringPage
from money_console.presentation.reports_page import ReportsPage
from money_console.presentation.review_page import ReviewPage
from money_console.presentation.settings_dialog import SettingsDialog
from money_console.presentation.start_dialog import StartDialog
from money_console.presentation.task_runner import TaskRunner
from money_console.presentation.theme import (
    ToneLabel,
    active_theme,
    active_vision,
    apply_theme,
    is_matrix,
    scaled,
    text_scale,
)
from money_console.presentation.toast import Toast
from money_console.presentation.users_page import UsersPage
from money_console.presentation.widgets import show_failure

logger = logging.getLogger(__name__)

BACKUP_CHECK_MS = 60 * 60 * 1000  # For those who leave the application open for days.
SIDEBAR_WIDTH = 190
SIDEBAR_ICON = 20
# What the widest and the tallest section need, so opening them never resizes the window.
MIN_CONTENT = QSize(772, 577)
MIN_CONSOLE_CONTENT = QSize(894, 566)  # Its letters are wider.

SECTIONS: tuple[tuple[str, tuple[type[Page], ...]], ...] = (
    ("", (DashboardPage,)),
    ("Día a día", (MovementsPage, AccountsPage)),
    ("Planificación", (BudgetsPage, GoalsPage, ReviewPage, RecurringPage, PlanPage)),
    ("Análisis", (ReportsPage,)),
    ("Configuración", (CategoriesPage, TagsPage, RatesPage, UsersPage)),
)


def _room() -> QSize:
    return MIN_CONSOLE_CONTENT if is_matrix() else MIN_CONTENT


class _SectionStack(QStackedWidget):
    """Sections created so far, with room for those that are not there yet."""

    def minimumSizeHint(self) -> QSize:  # noqa: N802
        if text_scale() > 1 and self.currentWidget() is not None:
            return self.currentWidget().minimumSizeHint()  # Only this one may need to scroll.
        return super().minimumSizeHint().expandedTo(_room())

    def heightForWidth(self, width: int) -> int:  # noqa: N802
        """Without this, the area would scroll to give each section its ideal height."""
        layout = self.currentWidget().layout() if text_scale() > 1 and self.count() else None
        return layout.totalMinimumHeightForWidth(width) if layout is not None else -1


class _SectionArea(QScrollArea):
    """With large texts, a section scrolls instead of asking for a window that does not fit."""

    def __init__(self, stack: _SectionStack, parent: QWidget) -> None:
        super().__init__(parent)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setWidgetResizable(True)
        self.setWidget(stack)
        stack.currentChanged.connect(lambda _index: stack.updateGeometry())

    def minimumSizeHint(self) -> QSize:  # noqa: N802
        return _room() if text_scale() > 1 else self.widget().minimumSizeHint()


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
        self.navigation.setSpacing(1)
        self.stack = _SectionStack(self)
        self.sections = tuple(
            section
            for _caption, sections in SECTIONS
            for section in sections
            if section is not UsersPage or admin is not None
        )
        self._captions = {sections[0]: caption for caption, sections in SECTIONS if caption}
        self._pages: dict[type[Page], Page] = {}
        for section in self.sections:
            self.navigation.add_section(section.title, self._captions.get(section, ""))
        self.navigation.currentRowChanged.connect(self._show_section)
        self.navigation.setCurrentRow(0)

        self.theme_button = QPushButton(self)
        self.theme_button.setToolTip("Cambiar el tema (Ctrl+Shift+T pasa al siguiente)")
        self.rgb_line = RgbLine(self)
        self.rain = CodeRain(self)
        sidebar = QWidget(self)
        sidebar.setObjectName("sidebar")
        sidebar.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        self.sidebar = sidebar
        sidebar_layout = QVBoxLayout(sidebar)
        sidebar_layout.setContentsMargins(0, 0, 1, 0)  # The border on the right stays visible.
        sidebar_layout.setSpacing(6)
        sidebar_layout.addWidget(self.navigation)
        sidebar_layout.addWidget(self.rain, 1)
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
        self.section_area = _SectionArea(self.stack, self)
        content.addWidget(self.section_area, 1)
        body.addLayout(content, 1)
        central = QWidget(self)
        layout = QVBoxLayout(central)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(self.rgb_line)
        layout.addLayout(body, 1)
        self.setCentralWidget(central)
        self.toast = Toast(central, self.section_area)

        self.statusBar().setSizeGripEnabled(False)  # The borders of the window already resize it.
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
        motion().finish_popups()  # One half open would make its window visible again.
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

    def page[P: Page](self, kind: type[P]) -> P:
        """Return a section, created the first time it is needed so the window opens sooner."""
        page = self._pages.get(kind)
        if page is None:
            extra = (self._admin,) if kind is UsersPage else ()
            page = self._pages[kind] = kind(self._context, self.runner, self, *extra)
            page.notified.connect(self._notify)
            page.section_requested.connect(self.open_section)
            page.history_requested.connect(self.open_record_history)
            page.activity_requested.connect(self.open_history)
            if isinstance(page, DashboardPage):
                self._connect_dashboard(page)
            self.stack.addWidget(page)
        return page

    def _connect_dashboard(self, page: DashboardPage) -> None:
        page.expense_button.clicked.connect(lambda: self.register(MovementKind.EXPENSE))
        page.income_button.clicked.connect(lambda: self.register(MovementKind.INCOME))
        page.transfer_button.clicked.connect(lambda: self.register_transfer())
        page.review_button.clicked.connect(lambda: self.open_section(ReviewPage.title))
        page.start_requested.connect(self.open_start_form)
        page.restore_requested.connect(lambda: self.data_actions.restore_backup())

    def _show_section(self, row: int) -> None:
        motion().show_page(self.stack, self.page(self.sections[row]))

    def open_section(self, title: str) -> None:
        titles = [section.title for section in self.sections]
        self.navigation.setCurrentRow(titles.index(title))

    def _replace_pages(self) -> None:
        """Start again after restoring a backup: filters and selections hold old ids."""
        old_pages, self._pages = self._pages, {}
        self.stack.setCurrentWidget(self.page(DashboardPage))
        for page in old_pages.values():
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
        for row, section in enumerate(self.sections):
            if section in self._captions:
                view_menu.addSeparator()
            self._add_action(
                view_menu,
                section.title,
                f"Ctrl+{row}" if row < 10 else None,  # There are ten digits.
                lambda _checked=False, r=row: self.navigation.setCurrentRow(r),
            )
        view_menu.addSeparator()
        view_menu.addMenu(self._build_theme_menu())
        self._add_action(view_menu, "Siguiente tema", "Ctrl+Shift+T", self._next_theme)
        view_menu.addSeparator()
        self._add_action(
            view_menu, "Historial de actividad…", "Ctrl+H", lambda: self.open_history()
        )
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
        menu.addSeparator()
        menu.addMenu(self._build_text_menu(menu))
        self.contrast_action = QAction("Contraste reforzado", menu, checkable=True)
        self.contrast_action.triggered.connect(lambda on: self.set_vision(high_contrast=on))
        self.warm_action = QAction("Tonos cálidos (menos luz azul)", menu, checkable=True)
        self.warm_action.triggered.connect(lambda on: self.set_vision(warm=on))
        menu.addActions([self.contrast_action, self.warm_action])
        self.theme_button.setMenu(menu)
        return menu

    def _build_text_menu(self, parent: QMenu) -> QMenu:
        menu = QMenu("Tamaño del texto", parent)
        group = QActionGroup(menu)
        self.text_actions: dict[TextSize, QAction] = {}
        for size, label in TEXT_SIZE_LABELS.items():
            action = QAction(label, group, checkable=True)
            action.triggered.connect(lambda _checked=False, s=size: self.set_vision(text_size=s))
            menu.addAction(action)
            self.text_actions[size] = action
        menu.addSeparator()
        self._add_action(menu, "Aumentar", "Ctrl++", lambda: self._step_text(1))
        self._add_action(menu, "Reducir", "Ctrl+-", lambda: self._step_text(-1))
        return menu

    def set_theme(self, name: ThemeName) -> None:
        """Change the look at once and remember it for the next start."""
        self._change_look(name, active_vision())
        self._save_ui(theme=name.value)

    def set_vision(self, **changes: object) -> None:
        """Change what helps this person to read, in any theme, and remember it."""
        vision = replace(active_vision(), **changes)
        self._change_look(active_theme(), vision)
        self._save_ui(
            text_size=vision.text_size.value,
            high_contrast=vision.high_contrast,
            warm_colors=vision.warm,
        )
        if "text_size" in changes:
            self._reload_page()  # What fits in a row depends on the size.

    def _step_text(self, step: int) -> None:
        sizes = list(TextSize)
        place = sizes.index(active_vision().text_size) + step
        if 0 <= place < len(sizes):
            self.set_vision(text_size=sizes[place])

    def _change_look(self, name: ThemeName, vision: Vision) -> None:
        origin = self.theme_button.mapTo(self, self.theme_button.rect().center())

        def change() -> None:
            apply_theme(QApplication.instance(), name, vision)
            self._sync_theme()

        motion().reveal(self, origin, change)

    def _next_theme(self) -> None:
        names = list(THEME_LABELS)
        self.set_theme(names[(names.index(active_theme()) + 1) % len(names)])

    def _sync_theme(self) -> None:
        name = active_theme()
        vision = active_vision()
        self.theme_actions[name].setChecked(True)
        self.text_actions[vision.text_size].setChecked(True)
        self.contrast_action.setChecked(vision.high_contrast)
        self.warm_action.setChecked(vision.warm)
        self.sidebar.setFixedWidth(scaled(SIDEBAR_WIDTH))
        self.navigation.setIconSize(QSize(1, 1) * scaled(SIDEBAR_ICON))
        self.theme_button.setText(f"Tema: {THEME_LABELS[name]}")
        for decoration in (self.rgb_line, *self.findChildren(MonthShadows)):
            decoration.sync_theme()
        palette = QApplication.palette()
        normal = palette.color(QPalette.ColorRole.Text)
        selected = palette.color(QPalette.ColorRole.HighlightedText)
        for row in range(self.navigation.count()):
            item = self.navigation.item(row)
            item.setIcon(section_icon(item.text(), normal, selected))
        for widget in (self.navigation, self.stack, self.section_area):
            widget.updateGeometry()  # Their sizes depend on the texts and on the theme.

    def _sync_animations(self) -> None:
        motion().set_enabled(self._context.settings.ui.animations)
        for animation in self.findChildren(Animation):
            animation.sync()
        self.rain.update()  # It is not even drawn without motion.

    def _save_ui(self, **values: object) -> None:
        """Store preferences whose loss is not worth interrupting the user."""
        try:
            self._context.settings = save_preferences(
                self._context.paths.config_file, self._context.settings, {"ui": values}
            )
        except SettingsError:
            logger.warning("Failed to save UI preferences.", exc_info=True)
            self._notify("No se pudo guardar la preferencia", Tone.WARNING)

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

    def open_history(self, types: tuple[str, ...] = ()) -> None:
        """Show what the user did and, with several users, who signed in."""
        load_access = None
        if self._admin is not None:
            load_access = self._admin.recent_access
        elif self._auth is not None:
            auth, name = self._auth, self._context.user.username
            load_access = lambda: auth.recent_access(name)  # noqa: E731
        dialog = ActivityDialog(
            self._context.services,
            self.runner,
            self,
            types=types,
            load_access=load_access,
            shows_everyone=self._admin is not None,
        )
        if types == ACCESSES:
            dialog.show_accesses()
        self._open_activity(dialog)

    def open_record_history(self, entity_type: str, record_id: int) -> None:
        self._open_activity(
            ActivityDialog(
                self._context.services, self.runner, self, record=(entity_type, record_id)
            )
        )

    def _open_activity(self, dialog: ActivityDialog) -> None:
        dialog.movement_requested.connect(self.open_movement)
        dialog.open()

    def open_movement(self, entity_type: str, record_id: int) -> None:
        """Show a movement, or a transfer, among those of its day."""
        self.open_section(MovementsPage.title)
        self.page(MovementsPage).find(entity_type, record_id)

    def _open_help(self) -> None:
        self.stack.currentWidget().open_help()

    def _reload_page(self) -> None:
        self.stack.currentWidget().reload()

    def register(self, kind: MovementKind) -> None:
        self.open_section(MovementsPage.title)
        self.page(MovementsPage).register(kind)

    def register_transfer(self, *, withdrawal: bool = False) -> None:
        self.open_section(MovementsPage.title)
        self.page(MovementsPage).register_transfer(withdrawal=withdrawal)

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

    def _notify(self, message: str, tone: Tone = Tone.POSITIVE) -> None:
        self.toast.show_message(message, tone)
        if tone is Tone.POSITIVE:
            self.rain.surge()

    def _show_about(self) -> None:
        QMessageBox.about(
            self,
            "Acerca de Personal Money Console",
            "Personal Money Console\n"
            "Tus finanzas personales con el método Kakeibo, "
            "en tu equipo y sin Internet.\n\n"
            f"Versión {__version__}",
        )
