"""History of what the user has done and of who signed in."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from datetime import date, datetime, time, timedelta

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QFont, QResizeEvent
from PySide6.QtWidgets import (
    QAbstractItemView,
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from money_console.application import AppServices
from money_console.application.activity_service import ACTIVITY_PAGE, ActivityPage
from money_console.application.ports import ActivityFilter, ActivityRecord
from money_console.application.ports.user_store import AccessEvent
from money_console.domain.enums import AuditAction
from money_console.presentation.activity_text import (
    ACTION_FILTERS,
    ACTION_LABELS,
    CREATIONS,
    DELETIONS,
    MOVEMENT_TYPES,
    TYPE_FILTERS,
    Detail,
    amount_of,
    describe_changes,
    describe_record,
    format_moment,
    kind_of,
    list_details,
    name_of,
)
from money_console.presentation.formatting import format_count
from money_console.presentation.help import add_help_key
from money_console.presentation.palettes import Tone
from money_console.presentation.task_runner import LatestTask, TaskRunner
from money_console.presentation.theme import ToneLabel, set_text_factor
from money_console.presentation.widgets import (
    ChoiceBox,
    Column,
    RecordTable,
    Segments,
    Tabs,
    TypingPause,
    show_failure,
)

ACCESS_LABELS: Mapping[str, str] = {
    "LOGIN": "Entró o desbloqueó la aplicación",
    "LOGIN_FAILED": "Intento fallido de entrar",
    "PASSWORD_CHANGED": "Cambió su contraseña",
    "PASSWORD_CHANGE_FAILED": "Intento fallido de cambiar la contraseña",
    "RECOVERY": "Recuperó el acceso con su código",
    "RECOVERY_FAILED": "Código de recuperación incorrecto",
    "USER_CREATED": "Usuario creado",
    "PASSWORD_RESET": "Contraseña restablecida por un administrador",
    "UNLOCKED": "Desbloqueado por un administrador",
    "ENABLED": "Usuario activado",
    "DISABLED": "Usuario desactivado",
    "ROLE_ADMIN": "Ahora es administrador",
    "ROLE_USER": "Ya no es administrador",
}
# How many days back each period goes, today included.
PERIODS: Mapping[int | None, str] = {
    None: "Todas las fechas",
    1: "Hoy",
    7: "Últimos 7 días",
    30: "Últimos 30 días",
    365: "Último año",
}
SIZE = QSize(1240, 680)
DETAIL_COLUMN = 4
LETTERS_WITH_DETAIL = 170
OLD_NOTE = (
    "Es anterior a la versión 0.6.0, cuando no se guardaban todos los datos: los que faltan "
    "se muestran como están ahora."
)


def _action_tone(record: ActivityRecord) -> Tone | None:
    if record.action in CREATIONS:
        return Tone.POSITIVE
    return Tone.NEGATIVE if record.action in DELETIONS else None


def _start_of(days: int | None) -> datetime | None:
    if days is None:
        return None
    first = date.today() - timedelta(days=days - 1)
    return datetime.combine(first, time.min).astimezone()


class ActivityDialog(QDialog):
    """Everything the user did, or what happened to one record; nothing here can be changed."""

    help_topic = "historial"
    movement_requested = Signal(str, int)

    def __init__(
        self,
        services: AppServices,
        runner: TaskRunner,
        parent: QWidget,
        *,
        types: tuple[str, ...] = (),
        record: tuple[str, int] | None = None,
        load_access: Callable[[], list[AccessEvent]] | None = None,
        shows_everyone: bool = False,
    ) -> None:
        super().__init__(parent)
        self._activity = services.activity
        self._runner = runner
        self._record = record
        self._offset = 0
        self._total: int | None = None
        self._tells_failure = False
        self._pages = LatestTask(runner, self, self._show_failure)
        self._counts = LatestTask(runner, self, self._show_failure)
        self.setWindowTitle("Historial de actividad")
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        add_help_key(self)

        self.tabs = Tabs(self)
        self.tabs.addTab(self._build_activity(types), "Actividad")
        if load_access is not None and record is None:
            self.tabs.addTab(self._build_access(shows_everyone), "Accesos")
            runner.run(load_access, self.access_table.set_records, self._show_failure, owner=self)
        else:
            self.tabs.tabBar().hide()
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close, self)
        buttons.button(QDialogButtonBox.StandardButton.Close).setText("Cerrar")
        buttons.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        layout.addWidget(self.tabs, 1)
        layout.addWidget(buttons)
        self.resize(SIZE.boundedTo(parent.window().size() - QSize(40, 40)))
        self._show_mode()
        self.table.setFocus()
        self.reload()

    def _build_activity(self, types: tuple[str, ...]) -> QWidget:
        tab = QWidget(self)
        content = QHBoxLayout()
        content.addLayout(self._build_list(tab), 8)
        content.addSpacing(8)
        content.addLayout(self._build_detail(tab), 5)
        layout = QVBoxLayout(tab)
        layout.addWidget(self._build_filters(tab, types))
        layout.addLayout(content, 1)
        return tab

    def _build_filters(self, tab: QWidget, types: tuple[str, ...]) -> QWidget:
        self.filters = QWidget(tab)
        self.text_edit = QLineEdit(self.filters)
        self.text_edit.setPlaceholderText("Buscar por nombre, cuenta, categoría o monto")
        self.text_edit.setClearButtonEnabled(True)
        self.type_box = ChoiceBox(TYPE_FILTERS, self.filters)
        self.type_box.set_value(types)
        self.period_box = ChoiceBox(PERIODS, self.filters)
        self.action_buttons = Segments(ACTION_FILTERS, self.filters)
        self._typing_pause = TypingPause(self._start_again, self.text_edit, parent=self)
        self.type_box.currentIndexChanged.connect(self._start_again)
        self.period_box.currentIndexChanged.connect(self._start_again)
        self.action_buttons.changed.connect(self._start_again)
        row = QHBoxLayout()
        row.addWidget(self.text_edit, 1)
        row.addWidget(self.type_box)
        row.addWidget(self.period_box)
        layout = QVBoxLayout(self.filters)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addLayout(row)
        layout.addWidget(self.action_buttons)
        return self.filters

    def _build_list(self, tab: QWidget) -> QVBoxLayout:
        self.table: RecordTable[ActivityRecord] = RecordTable(
            (
                Column("Cuándo", lambda r: format_moment(r.occurred_at)),
                Column("Acción", lambda r: ACTION_LABELS[r.action], color=_action_tone),
                Column("Registro", lambda r: " · ".join(filter(None, (kind_of(r), name_of(r))))),
                Column("Monto", amount_of, numeric=True),
                Column("Detalle", describe_changes),
            ),
            stretch=(2, DETAIL_COLUMN),
            empty_text="No hay actividad con estos filtros.",
            parent=tab,
        )
        self.table.selection_changed.connect(self._show_detail)
        self.page_label = QLabel(tab)
        self.previous_button = QPushButton("Anterior", tab)
        self.previous_button.clicked.connect(lambda: self._turn_page(-ACTIVITY_PAGE))
        self.next_button = QPushButton("Siguiente", tab)
        self.next_button.clicked.connect(lambda: self._turn_page(ACTIVITY_PAGE))
        pages = QHBoxLayout()
        pages.addWidget(self.page_label, 1)
        for button in (self.previous_button, self.next_button):
            button.setAutoDefault(False)
            button.hide()
            pages.addWidget(button)
        layout = QVBoxLayout()
        layout.addWidget(self.table, 1)
        layout.addLayout(pages)
        return layout

    def _build_detail(self, tab: QWidget) -> QVBoxLayout:
        self.name_label = QLabel(tab)
        self.name_label.setWordWrap(True)
        self.name_label.setTextFormat(Qt.TextFormat.PlainText)
        set_text_factor(self.name_label, 1.1, QFont.Weight.DemiBold)
        self.moment_label = ToneLabel(Tone.MUTED, parent=tab)
        self.detail_table: RecordTable[Detail] = RecordTable(
            (
                Column("Dato", lambda d: d.label),
                Column("Antes", lambda d: d.before),
                Column("Después", lambda d: d.after),
            ),
            stretch=(1, 2),
            is_muted=lambda d: d.is_muted,
            empty_text="Elige una fila para ver sus datos.",
            parent=tab,
        )
        self.detail_table.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.old_label = ToneLabel(Tone.MUTED, OLD_NOTE, tab)
        self.only_button = QPushButton(tab)
        self.only_button.clicked.connect(self._toggle_record)
        self.go_button = QPushButton("Ver en Movimientos", tab)
        self.go_button.clicked.connect(self._go_to_movement)
        actions = QHBoxLayout()
        for button in (self.only_button, self.go_button):
            button.setAutoDefault(False)
            actions.addWidget(button)
        actions.addStretch()
        layout = QVBoxLayout()
        layout.addWidget(self.name_label)
        layout.addWidget(self.moment_label)
        layout.addWidget(self.detail_table, 1)
        layout.addWidget(self.old_label)
        layout.addLayout(actions)
        return layout

    def _build_access(self, shows_everyone: bool) -> QWidget:
        self.access_tab = QWidget(self)
        columns = [
            Column("Cuándo", lambda e: format_moment(e.occurred_at)),
            Column("Usuario", lambda e: e.username or "Nombre desconocido"),
            Column(
                "Qué pasó",
                lambda e: ACCESS_LABELS.get(e.event, e.event),
                color=lambda e: Tone.NEGATIVE if e.event.endswith("_FAILED") else None,
            ),
        ]
        if not shows_everyone:
            del columns[1]
        self.access_table: RecordTable[AccessEvent] = RecordTable(
            columns,
            stretch=len(columns) - 1,
            empty_text="Aún no hay accesos registrados.",
            parent=self.access_tab,
        )
        note = ToneLabel(
            Tone.MUTED,
            "Si ves un intento que no reconoces, cambia tu contraseña en Archivo.",
            self.access_tab,
        )
        layout = QVBoxLayout(self.access_tab)
        layout.addWidget(self.access_table, 1)
        layout.addWidget(note)
        return self.access_tab

    def show_accesses(self) -> None:
        self.tabs.setCurrentWidget(self.access_tab)

    def resizeEvent(self, event: QResizeEvent) -> None:  # noqa: N802
        super().resizeEvent(event)
        # In a small window the names matter more: the data of a row are at its side.
        needed = self.fontMetrics().horizontalAdvance("x" * LETTERS_WITH_DETAIL)
        self.table.setColumnHidden(DETAIL_COLUMN, self.width() < needed)

    def criteria(self) -> ActivityFilter:
        if self._record is not None:
            return ActivityFilter((self._record[0],), entity_id=self._record[1])
        return ActivityFilter(
            self.type_box.value(),
            self.action_buttons.value(),
            since=_start_of(self.period_box.value()),
            search_text=self.text_edit.text(),
        )

    def reload(self) -> None:
        """Read the page and, apart because it takes longer, how many events there are."""
        self._load_page()
        criteria, activity = self.criteria(), self._activity
        self._counts.run(lambda: activity.count_by_action(criteria), self._show_counts)

    def _load_page(self) -> None:
        criteria, offset, activity = self.criteria(), self._offset, self._activity
        self._pages.run(lambda: activity.list_page(criteria, offset=offset), self._show_page)

    def _show_failure(self, exc: Exception) -> None:
        """Tell it once: what is read at the same time also fails at the same time."""
        if not self._tells_failure:
            self._tells_failure = True
            show_failure(self, exc)
            self._tells_failure = False

    def _start_again(self) -> None:
        self._typing_pause.stop()
        self._offset = 0
        self._total = None
        self.reload()

    def _turn_page(self, step: int) -> None:
        self._offset = max(self._offset + step, 0)
        self._load_page()

    def _show_page(self, page: ActivityPage) -> None:
        self.table.set_records(page.records)
        if self.table.selected() is None:
            self.table.scrollToTop()
            self.table.selectRow(0)  # So its details are in sight from the beginning.
        self.previous_button.setEnabled(page.offset > 0)
        self.next_button.setEnabled(page.has_more)
        for button in (self.previous_button, self.next_button):
            button.setVisible(page.offset > 0 or page.has_more)
        self._describe_page()

    def _show_counts(self, counts: Mapping[AuditAction, int]) -> None:
        found = {
            actions: sum(counts.get(action, 0) for action in actions or counts)
            for actions in ACTION_FILTERS
        }
        self.action_buttons.set_counts(found)
        self._total = found[() if self._record is not None else self.action_buttons.value()]
        self._describe_page()

    def _describe_page(self) -> None:
        shown = len(self.table.records)
        if not shown:
            text = ""
        elif self._total is None:
            text = f"{self._offset + 1} a {self._offset + shown}"
        else:
            total = format_count(self._total)
            text = f"{self._offset + 1} a {self._offset + shown} de {total}"
        self.page_label.setText(text)

    def _show_detail(self) -> None:
        record = self.table.selected()
        self.name_label.setText("" if record is None else describe_record(record))
        self.moment_label.setText(
            ""
            if record is None
            else f"{ACTION_LABELS[record.action]} · {format_moment(record.occurred_at)}"
        )
        self.detail_table.set_records([] if record is None else list_details(record))
        self.old_label.setVisible(record is not None and record.is_from_now)
        has_identity = record is not None and record.entity_id is not None
        self.only_button.setEnabled(has_identity or self._record is not None)
        self.go_button.setVisible(has_identity and record.entity_type in MOVEMENT_TYPES)

    def _show_mode(self) -> None:
        shows_one = self._record is not None
        self.filters.setHidden(shows_one)
        self.only_button.setText("Ver todos los registros" if shows_one else "Solo este registro")

    def _toggle_record(self) -> None:
        """Go from everything to what happened to the chosen record, and back."""
        record = self.table.selected()
        if self._record is not None:
            self._record = None
        elif record is not None and record.entity_id is not None:
            self._record = (record.entity_type, record.entity_id)
        self._show_mode()
        self._start_again()

    def _go_to_movement(self) -> None:
        record = self.table.selected()
        if record is not None and record.entity_id is not None:
            self.movement_requested.emit(record.entity_type, record.entity_id)
            self.accept()
