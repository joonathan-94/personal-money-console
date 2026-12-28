from __future__ import annotations

from datetime import date

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QWidget,
)

from money_console.application.dto import MovementDTO, MovementPage, TransferDTO
from money_console.application.ports import MovementFilter
from money_console.bootstrap import AppContext
from money_console.domain.enums import MovementDirection, MovementKind
from money_console.presentation.formatting import (
    KAKEIBO_GROUP_LABELS,
    MOVEMENT_KIND_LABELS,
    InputError,
    format_date,
    format_signed,
)
from money_console.presentation.movement_dialog import MovementDialog, MovementLookups
from money_console.presentation.pages import Page
from money_console.presentation.task_runner import TaskRunner
from money_console.presentation.theme import Tone, ToneLabel
from money_console.presentation.transfer_dialog import TransferDialog, transfer_accounts
from money_console.presentation.widgets import (
    AmountEdit,
    ChoiceBox,
    Column,
    DateEdit,
    RecordTable,
    confirm,
)

PAGE_SIZE = 100
TYPING_DELAY_MS = 300


def _counterpart(movement: MovementDTO) -> str:
    preposition = "Hacia" if movement.kind is MovementKind.TRANSFER_OUT else "Desde"
    return f"{preposition} {movement.counterpart_account_name}"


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

    def __init__(self, context: AppContext, runner: TaskRunner, parent: QWidget) -> None:
        super().__init__(context, runner, parent)
        self._offset = 0
        self._build_toolbar()
        self._build_filters()
        self.table: RecordTable[MovementDTO] = RecordTable(
            (
                Column("Fecha", lambda m: format_date(m.occurred_on)),
                Column("Tipo", lambda m: MOVEMENT_KIND_LABELS[m.kind]),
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
            stretch=2,
            is_muted=lambda m: m.is_deleted,
            parent=self,
        )
        self.page_layout.addWidget(self.table, 1)
        self.detail_label = QLabel(self)
        self.detail_label.setWordWrap(True)
        self.detail_label.setTextFormat(Qt.TextFormat.PlainText)
        self.page_layout.addWidget(self.detail_label)
        self._build_pager()

        self.table.selection_changed.connect(self._sync_selection)
        self.table.doubleClicked.connect(self._edit_selected)
        self._sync_selection()

    def _build_toolbar(self) -> None:
        toolbar = QHBoxLayout()
        self.expense_button = QPushButton("Nuevo gasto", self)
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
        self.deleted_check = QCheckBox("Ver eliminados", self)
        self.clear_button = QPushButton("Limpiar", self)

        # Two independent rows, so that a wide control in one does not widen the other.
        choices = QHBoxLayout()
        for widget in (
            self.text_edit,
            self.account_filter,
            self.kind_filter,
            self.category_filter,
            self.group_filter,
        ):
            choices.addWidget(widget, 1)
        ranges = QHBoxLayout()
        for check, edit in ((self.from_check, self.from_edit), (self.to_check, self.to_edit)):
            ranges.addWidget(check)
            ranges.addWidget(edit)
            edit.setEnabled(False)
            check.toggled.connect(edit.setEnabled)
            check.toggled.connect(self._apply_filters)
            edit.dateChanged.connect(self._apply_filters)
        for amount in (self.min_edit, self.max_edit):
            amount.setMinimumWidth(100)
            ranges.addWidget(amount, 1)
        ranges.addWidget(self.deleted_check)
        ranges.addWidget(self.clear_button)
        self.page_layout.addLayout(choices)
        self.page_layout.addLayout(ranges)

        self.filter_error = ToneLabel(Tone.NEGATIVE, parent=self)
        self.filter_error.hide()
        self.page_layout.addWidget(self.filter_error)

        self._typing_timer = QTimer(self)
        self._typing_timer.setSingleShot(True)
        self._typing_timer.setInterval(TYPING_DELAY_MS)
        self._typing_timer.timeout.connect(self._apply_filters)
        for edit in (self.text_edit, self.min_edit, self.max_edit):
            edit.textChanged.connect(lambda _text: self._typing_timer.start())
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

    def reload(self) -> None:
        try:
            criteria = self.current_filter()
        except InputError as exc:
            self.filter_error.setText(str(exc))
            self.filter_error.show()
            return
        self.filter_error.hide()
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

        def open_dialog(lookups: MovementLookups) -> None:
            if movement is None and not lookups.accounts_for(kind):
                self._explain_missing("una cuenta activa", "Cuentas")
                return
            if (
                movement is None
                and kind is MovementKind.EXPENSE
                and not lookups.active_categories()
            ):
                self._explain_missing("una categoría activa", "Categorías")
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

        self.run(lambda: MovementLookups.load(services), open_dialog)

    def register_transfer(self, *, withdrawal: bool = False) -> None:
        """Open the form for a new transfer or cash withdrawal."""
        services = self.services

        def open_dialog(lookups: MovementLookups) -> None:
            sources, destinations = transfer_accounts(lookups, withdrawal=withdrawal)
            if withdrawal and not (sources and destinations):
                self._explain_missing("una cuenta bancaria y una de efectivo", "Cuentas")
            elif len(destinations) < 2 and not withdrawal:
                self._explain_missing("dos cuentas", "Cuentas")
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

    def _explain_missing(self, what: str, section: str) -> None:
        QMessageBox.information(
            self,
            "Falta un dato",
            f"Primero necesitas {what}. Puedes agregar lo que falte en la sección {section}.",
        )

    def _apply_filters(self) -> None:
        self._typing_timer.stop()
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
        last = self._offset + len(page.items)
        self.total_label.setText(
            f"{self._offset + 1} a {last} de {page.total}" if page.total else "Sin movimientos"
        )
        self.previous_button.setEnabled(self._offset > 0)
        self.next_button.setEnabled(last < page.total)

    def _sync_selection(self) -> None:
        movement = self.table.selected()
        deleted = movement is not None and movement.is_deleted
        self.edit_button.setEnabled(movement is not None and not deleted)
        self.delete_button.setEnabled(movement is not None)
        self.delete_button.setText("Restaurar" if deleted else "Eliminar")
        self.detail_label.setText(self._describe(movement) if movement else "")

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
                "Podrás recuperarlo con «Ver eliminados»."
            )
            message = f"{noun} eliminad{ending}"
        if confirm(self, accept, f"{self._describe(movement)}\n\n{question}", accept):
            self.run(lambda: action(record_id), lambda _result: self._finish_toggle(message))

    def _finish_toggle(self, message: str) -> None:
        self.notified.emit(message)
        self.reload()
