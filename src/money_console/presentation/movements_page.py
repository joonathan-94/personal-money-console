from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace
from datetime import date

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from money_console.application.dto import MovementDTO, MovementPage, TransferDTO
from money_console.application.ports import MovementFilter
from money_console.bootstrap import AppContext
from money_console.domain.enums import MovementDirection, MovementKind
from money_console.presentation.activity_text import MOVEMENT_TYPES
from money_console.presentation.formatting import (
    KAKEIBO_GROUP_LABELS,
    MOVEMENT_KIND_LABELS,
    InputError,
    format_date,
    format_signed,
)
from money_console.presentation.motion import motion
from money_console.presentation.movement_dialog import MovementDialog, MovementLookups
from money_console.presentation.pages import Page
from money_console.presentation.palettes import Tone
from money_console.presentation.task_runner import TaskRunner
from money_console.presentation.theme import ToneLabel
from money_console.presentation.transfer_dialog import TransferDialog, transfer_accounts
from money_console.presentation.widgets import (
    AmountEdit,
    ChoiceBox,
    Column,
    DateEdit,
    EmptyState,
    PrimaryButton,
    RecordTable,
    TypingPause,
    confirm,
)

PAGE_SIZE = 100


def _counterpart(movement: MovementDTO) -> str:
    preposition = "Hacia" if movement.kind is MovementKind.TRANSFER_OUT else "Desde"
    return f"{preposition} {movement.counterpart_account_name}"


def _kind(movement: MovementDTO) -> str:
    # The description already says where a transfer goes to or comes from.
    is_transfer = movement.kind in (MovementKind.TRANSFER_OUT, MovementKind.TRANSFER_IN)
    return "Transferencia" if is_transfer else MOVEMENT_KIND_LABELS[movement.kind]


def _summary(movement: MovementDTO) -> str:
    """Text for the description column, which also tells what a transfer is about."""
    context = None
    if movement.counterpart_account_name:
        context = _counterpart(movement)
    elif movement.is_transfer_fee:
        context = "Comisión de transferencia"
    return " · ".join(text for text in (context, movement.description) if text) or "—"


class MovementsPage(Page):
    title = "Movimientos"
    help_topic = "movimientos"
    history_types = MOVEMENT_TYPES

    def __init__(self, context: AppContext, runner: TaskRunner, parent: QWidget) -> None:
        super().__init__(context, runner, parent)
        self._offset = 0
        self._is_filtered = False
        self._wanted: Callable[[MovementDTO], bool] | None = None
        self._build_toolbar()
        self._build_filters()
        self.table: RecordTable[MovementDTO] = RecordTable(
            (
                Column("Fecha", lambda m: format_date(m.occurred_on)),
                Column("Tipo", _kind),
                Column("Descripción", _summary),
                Column("Categoría", lambda m: m.category_name or "—"),
                Column("Cuenta", lambda m: m.account_name),
                Column(
                    "Monto",
                    lambda m: format_signed(m.amount, m.direction),
                    numeric=True,
                    color=lambda m: (
                        Tone.POSITIVE if m.direction is MovementDirection.INFLOW else None
                    ),
                ),
            ),
            stretch=(2, 3, 4),
            is_muted=lambda m: m.is_deleted,
            parent=self,
        )
        self.page_layout.addWidget(self.table, 1)
        self.empty_state = EmptyState(
            "Registra lo que ganas y lo que gastas. Anotarlo el mismo día toma unos segundos "
            "y es la base del método Kakeibo.",
            self,
            ("Nuevo gasto", lambda: self.register(MovementKind.EXPENSE)),
            ("Nuevo ingreso", lambda: self.register(MovementKind.INCOME)),
        )
        self.no_matches = EmptyState(
            "Ningún movimiento coincide con los filtros.",
            self,
            ("Limpiar filtros", self.clear_filters),
        )
        for state in (self.empty_state, self.no_matches):
            state.hide()
            self.page_layout.addWidget(state, 1)
        self.detail_label = QLabel(self)
        self.detail_label.setWordWrap(True)
        self.detail_label.setTextFormat(Qt.TextFormat.PlainText)
        self.detail_label.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
        self.page_layout.addWidget(self.detail_label)
        self._build_pager()

        self.table.selection_changed.connect(self._sync_selection)
        self.table.doubleClicked.connect(self._edit_selected)
        self.table.set_actions(self.edit_button, delete=self.delete_button)
        self.table.set_history(self._show_history)
        self._sync_selection()

    def _build_toolbar(self) -> None:
        toolbar = QHBoxLayout()
        self.expense_button = PrimaryButton("Nuevo gasto", self)
        self.income_button = QPushButton("Nuevo ingreso", self)
        self.adjustment_button = QPushButton("Nuevo ajuste", self)
        self.transfer_button = QPushButton("Transferir", self)
        self.withdrawal_button = QPushButton("Retirar efectivo", self)
        self.edit_button = QPushButton("Editar", self)
        self.delete_button = QPushButton("Eliminar", self)
        for button in (
            self.expense_button,
            self.income_button,
            self.transfer_button,
            self.withdrawal_button,
            self.adjustment_button,
        ):
            toolbar.addWidget(button)
        toolbar.addStretch()
        toolbar.addWidget(self.edit_button)
        toolbar.addWidget(self.delete_button)
        self.page_layout.addLayout(toolbar)
        self.expense_button.clicked.connect(lambda: self.register(MovementKind.EXPENSE))
        self.income_button.clicked.connect(lambda: self.register(MovementKind.INCOME))
        self.adjustment_button.clicked.connect(lambda: self.register(MovementKind.ADJUSTMENT))
        self.transfer_button.clicked.connect(lambda: self.register_transfer())
        self.withdrawal_button.clicked.connect(lambda: self.register_transfer(withdrawal=True))
        self.edit_button.clicked.connect(self._edit_selected)
        self.delete_button.clicked.connect(self._toggle_deleted)

    def _build_filters(self) -> None:
        self.text_edit = QLineEdit(self)
        self.text_edit.setPlaceholderText("Buscar en la descripción")
        self.text_edit.setClearButtonEnabled(True)
        self.account_filter = ChoiceBox({None: "Todas las cuentas"}, self)
        self.kind_filter = ChoiceBox({None: "Todos los tipos"} | MOVEMENT_KIND_LABELS, self)
        self.category_filter = ChoiceBox({None: "Todas las categorías"}, self)
        self.group_filter = ChoiceBox({None: "Todos los grupos"} | KAKEIBO_GROUP_LABELS, self)
        # Long names must not widen the window.
        for box in (
            self.account_filter,
            self.kind_filter,
            self.category_filter,
            self.group_filter,
        ):
            box.setSizeAdjustPolicy(
                QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
            )
            box.setMinimumContentsLength(9)
        self.from_check = QCheckBox("Desde", self)
        self.from_edit = DateEdit(date.today().replace(day=1), self)
        self.to_check = QCheckBox("Hasta", self)
        self.to_edit = DateEdit(parent=self)
        self.min_edit = AmountEdit(self, placeholder="Monto mínimo")
        self.max_edit = AmountEdit(self, placeholder="Monto máximo")
        self.deleted_check = QCheckBox("Incluir eliminados", self)
        self.clear_button = QPushButton("Limpiar filtros", self)

        self.more_button = QPushButton(self)
        self.more_button.setCheckable(True)

        common = QHBoxLayout()
        for widget in (self.text_edit, self.account_filter, self.category_filter):
            common.addWidget(widget, 1)
        common.addWidget(self.more_button)
        common.addWidget(self.clear_button)
        # The filters of every day stay in sight; the others open on demand.
        self.more_filters = QWidget(self)
        more = QVBoxLayout(self.more_filters)
        more.setContentsMargins(0, 0, 0, 0)
        more.setSpacing(12)
        choices = QHBoxLayout()
        for widget in (self.kind_filter, self.group_filter, self.min_edit, self.max_edit):
            choices.addWidget(widget, 1)
        ranges = QHBoxLayout()
        for check, edit in ((self.from_check, self.from_edit), (self.to_check, self.to_edit)):
            ranges.addWidget(check)
            ranges.addWidget(edit)
            edit.setEnabled(False)
            check.toggled.connect(edit.setEnabled)
            check.toggled.connect(self._apply_filters)
            edit.dateChanged.connect(self._apply_filters)
        ranges.addWidget(self.deleted_check)
        ranges.addStretch()
        more.addLayout(choices)
        more.addLayout(ranges)
        self.more_filters.hide()
        self.more_button.toggled.connect(self._show_more_filters)
        self.page_layout.addLayout(common)
        self.page_layout.addWidget(self.more_filters)
        self._sync_filter_buttons()

        self.filter_error = ToneLabel(Tone.NEGATIVE, parent=self)
        self.filter_error.hide()
        self.page_layout.addWidget(self.filter_error)

        self._typing_pause = TypingPause(
            self._apply_filters, self.text_edit, self.min_edit, self.max_edit, parent=self
        )
        for box in (
            self.account_filter,
            self.kind_filter,
            self.category_filter,
            self.group_filter,
        ):
            box.currentIndexChanged.connect(self._apply_filters)
        self.deleted_check.toggled.connect(self._apply_filters)
        self.clear_button.clicked.connect(self.clear_filters)

    def _build_pager(self) -> None:
        pager = QHBoxLayout()
        self.total_label = QLabel(self)
        self.previous_button = QPushButton("Anterior", self)
        self.next_button = QPushButton("Siguiente", self)
        pager.addWidget(self.total_label)
        pager.addStretch()
        pager.addWidget(self.previous_button)
        pager.addWidget(self.next_button)
        self.page_layout.addLayout(pager)
        self.previous_button.clicked.connect(lambda: self._move_page(-PAGE_SIZE))
        self.next_button.clicked.connect(lambda: self._move_page(PAGE_SIZE))

    def current_filter(self) -> MovementFilter:
        return MovementFilter(
            account_id=self.account_filter.value(),
            kind=self.kind_filter.value(),
            category_id=self.category_filter.value(),
            kakeibo_group=self.group_filter.value(),
            start_date=self.from_edit.value() if self.from_check.isChecked() else None,
            end_date=self.to_edit.value() if self.to_check.isChecked() else None,
            search_text=self.text_edit.text(),
            min_amount=self.min_edit.value_or_none(),
            max_amount=self.max_edit.value_or_none(),
            include_deleted=self.deleted_check.isChecked(),
        )

    def clear_filters(self) -> None:
        for box in (
            self.account_filter,
            self.kind_filter,
            self.category_filter,
            self.group_filter,
        ):
            box.set_value(None)
        for edit in (self.text_edit, self.min_edit, self.max_edit):
            edit.clear()
        for check in (self.from_check, self.to_check, self.deleted_check):
            check.setChecked(False)
        self._apply_filters()

    def find(self, entity_type: str, record_id: int) -> None:
        """Choose a movement or a transfer in the list, whatever the filters were."""
        services = self.services
        if entity_type == "Transfer":
            self.run(
                lambda: services.transfers.get(record_id),
                lambda found: self._show_day_of(
                    found, lambda m: m.transfer_id == record_id and not m.is_transfer_fee
                ),
            )
        else:
            self.run(
                lambda: services.movements.get(record_id),
                lambda found: self._show_day_of(found, lambda m: m.id == record_id),
            )

    def _show_day_of(
        self, record: MovementDTO | TransferDTO, is_wanted: Callable[[MovementDTO], bool]
    ) -> None:
        self.clear_filters()
        self._wanted = is_wanted
        for check, edit in ((self.from_check, self.from_edit), (self.to_check, self.to_edit)):
            edit.set_value(record.occurred_on)
            check.setChecked(True)
        self.deleted_check.setChecked(record.is_deleted)

    def _hidden_filters(self) -> int:
        """How many of the filters that can be out of sight are in use."""
        return sum(
            (
                self.kind_filter.value() is not None,
                self.group_filter.value() is not None,
                bool(self.min_edit.text().strip()),
                bool(self.max_edit.text().strip()),
                self.from_check.isChecked(),
                self.to_check.isChecked(),
                self.deleted_check.isChecked(),
            )
        )

    def _show_more_filters(self, visible: bool) -> None:
        self.more_filters.setVisible(visible)
        if visible:
            motion().appear(self.more_filters)
        self._sync_filter_buttons()

    def _sync_filter_buttons(self) -> None:
        used = self._hidden_filters()
        label = "Menos filtros" if self.more_button.isChecked() else "Más filtros"
        self.more_button.setText(f"{label} ({used})" if used else label)
        self.clear_button.setEnabled(
            used > 0
            or bool(self.text_edit.text())
            or self.account_filter.value() is not None
            or self.category_filter.value() is not None
        )

    def reload(self) -> None:
        self._sync_filter_buttons()
        try:
            criteria = self.current_filter()
        except InputError as exc:
            self.filter_error.setText(str(exc))
            self.filter_error.show()
            return
        self.filter_error.hide()
        # Deleted movements add to the list, they do not narrow it.
        plain = replace(criteria, include_deleted=False, search_text=criteria.search_text or None)
        self._is_filtered = plain != MovementFilter()
        services, offset = self.services, self._offset

        self.load(
            lambda: services.movements.search(criteria, limit=PAGE_SIZE, offset=offset),
            self._show_movements,
        )

    def register(self, kind: MovementKind) -> None:
        """Open the form for a new movement of the given kind."""
        self._open_editor(kind, None)

    def _open_editor(self, kind: MovementKind, movement: MovementDTO | None) -> None:
        services = self.services
        habits_of = kind if self._context.settings.ui.suggestions else None

        def open_dialog(lookups: MovementLookups) -> None:
            if movement is None and not lookups.accounts_for(kind):
                self.explain_missing("una cuenta activa", "Cuentas")
                return
            if (
                movement is None
                and kind is MovementKind.EXPENSE
                and not lookups.active_categories()
            ):
                self.explain_missing("una categoría activa", "Categorías")
                return
            dialog = MovementDialog(
                services.movements,
                self._runner,
                self,
                kind,
                lookups,
                self._context.settings,
                movement,
            )
            label = MOVEMENT_KIND_LABELS[kind]
            self.open_form(dialog, f"{label} guardado")

        self.run(lambda: MovementLookups.load(services, habits_of), open_dialog)

    def register_transfer(self, *, withdrawal: bool = False) -> None:
        """Open the form for a new transfer or cash withdrawal."""
        services = self.services

        def open_dialog(lookups: MovementLookups) -> None:
            sources, destinations = transfer_accounts(lookups, withdrawal=withdrawal)
            if withdrawal and not (sources and destinations):
                self.explain_missing("una cuenta bancaria y una de efectivo", "Cuentas")
            elif len(destinations) < 2 and not withdrawal:
                self.explain_missing("dos cuentas", "Cuentas")
            else:
                self._show_transfer_form(lookups, None, withdrawal=withdrawal)

        self.run(lambda: MovementLookups.load(services), open_dialog)

    def _open_transfer_editor(self, transfer_id: int) -> None:
        services = self.services
        self.run(
            lambda: (MovementLookups.load(services), services.transfers.get(transfer_id)),
            lambda result: self._show_transfer_form(*result),
        )

    def _show_transfer_form(
        self, lookups: MovementLookups, transfer: TransferDTO | None, *, withdrawal: bool = False
    ) -> None:
        dialog = TransferDialog(
            self.services.transfers,
            self._runner,
            self,
            lookups,
            self._context.settings,
            transfer,
            withdrawal=withdrawal,
        )
        self.open_form(dialog, "Retiro guardado" if withdrawal else "Transferencia guardada")

    def _apply_filters(self) -> None:
        self._typing_pause.stop()
        self._offset = 0
        self.reload()

    def _move_page(self, delta: int) -> None:
        self._offset = max(0, self._offset + delta)
        self.reload()

    def _show_movements(self, page: MovementPage) -> None:
        if not page.items and page.total:
            # The last page became empty, for example after deleting its only movement.
            self._offset = (page.total - 1) // PAGE_SIZE * PAGE_SIZE
            self.reload()
            return
        self.account_filter.set_choices(
            {None: "Todas las cuentas"} | {a.id: a.name for a in page.catalog.accounts}
        )
        self.category_filter.set_choices(
            {None: "Todas las categorías"} | {c.id: c.name for c in page.catalog.categories}
        )
        self.table.set_records(page.items)
        if self._wanted is not None:
            found = next(filter(self._wanted, page.items), None)
            self._wanted = None
            if found is not None:
                self.table.select(found.id)
                self.table.setFocus()
        self.table.setVisible(bool(page.total))
        self.detail_label.setVisible(bool(page.total))
        self.empty_state.setVisible(not page.total and not self._is_filtered)
        self.no_matches.setVisible(not page.total and self._is_filtered)
        last = self._offset + len(page.items)
        self.total_label.setText(
            f"{self._offset + 1} a {last} de {page.total}" if page.total else ""
        )
        for button in (self.previous_button, self.next_button):
            button.setVisible(page.total > PAGE_SIZE)
        self.previous_button.setEnabled(self._offset > 0)
        self.next_button.setEnabled(last < page.total)

    def _show_history(self, movement: MovementDTO) -> None:
        # The two movements of a transfer change together, so the history is that of both.
        if movement.transfer_id is not None:
            self.history_requested.emit("Transfer", movement.transfer_id)
        else:
            self.history_requested.emit("Movement", movement.id)

    def _sync_selection(self) -> None:
        movement = self.table.selected()
        deleted = movement is not None and movement.is_deleted
        self.edit_button.setEnabled(movement is not None and not deleted)
        self.delete_button.setEnabled(movement is not None)
        self.delete_button.setText("Restaurar" if deleted else "Eliminar")
        self.detail_label.setText(
            self._describe(movement) if movement else "Elige un movimiento para ver su detalle."
        )
        # Always two lines: the rows must not move under the mouse between two clicks.
        self.detail_label.setMinimumHeight(self.detail_label.fontMetrics().lineSpacing() * 2)

    @staticmethod
    def _describe(movement: MovementDTO) -> str:
        parts = [
            f"{MOVEMENT_KIND_LABELS[movement.kind]} de {movement.amount} "
            f"el {format_date(movement.occurred_on)} en {movement.account_name}"
        ]
        if movement.counterpart_account_name:
            parts.append(_counterpart(movement))
        if movement.is_transfer_fee:
            parts.append("Comisión de una transferencia")
        if movement.category_name and movement.kakeibo_group:
            group = KAKEIBO_GROUP_LABELS[movement.kakeibo_group]
            parts.append(f"{movement.category_name} ({group})")
        if movement.installments:
            parts.append(f"En {movement.installments} cuotas")
        if movement.tags:
            parts.append("Etiquetas: " + ", ".join(tag.name for tag in movement.tags))
        if movement.is_deleted:
            parts.append("Eliminado")
        return " · ".join(parts) + (f"\n{movement.description}" if movement.description else "")

    def _edit_selected(self) -> None:
        movement = self.table.selected()
        if movement is None or movement.is_deleted:
            return
        if movement.transfer_id is not None:
            self._open_transfer_editor(movement.transfer_id)
        else:
            self._open_editor(movement.kind, movement)

    def _toggle_deleted(self) -> None:
        movement = self.table.selected()
        if movement is None:
            return
        if movement.transfer_id is not None:
            service, record_id = self.services.transfers, movement.transfer_id
            what = "esta transferencia completa, con sus dos movimientos y su comisión"
            noun, ending = "Transferencia", "a"
        else:
            service, record_id = self.services.movements, movement.id
            what, noun, ending = "este movimiento", "Movimiento", "o"
        if movement.is_deleted:
            accept, action = "Restaurar", service.restore
            question = f"¿Restaurar {what}? Volverá a afectar los saldos."
            message = f"{noun} restaurad{ending}"
        else:
            accept, action = "Eliminar", service.delete
            question = (
                f"¿Eliminar {what}? Dejará de afectar los saldos y las metas vinculadas.\n\n"
                "Podrás recuperarlo con «Incluir eliminados»."
            )
            message = f"{noun} eliminad{ending}"
        question = f"{self._describe(movement)}\n\n{question}"
        if confirm(self, accept, question, accept, danger=not movement.is_deleted):
            self.run(lambda: action(record_id), lambda _result: self._finish_toggle(message))

    def _finish_toggle(self, message: str) -> None:
        self.notified.emit(message)
        self.reload()
