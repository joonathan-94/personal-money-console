"""Page base class and the catalog pages: accounts, categories and tags."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from typing import Any

from PySide6.QtCore import Signal
from PySide6.QtGui import QShowEvent
from PySide6.QtWidgets import (
    QCheckBox,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from money_console.application import AppServices
from money_console.application.dto import AccountDTO, CategoryDTO, TagDTO
from money_console.bootstrap import AppContext
from money_console.domain.enums import CurrencyUnit
from money_console.domain.money import Money
from money_console.domain.period import Period
from money_console.presentation.card_panel import CardPanel, StatementDialog
from money_console.presentation.catalog_dialogs import AccountDialog, CategoryDialog, TagDialog
from money_console.presentation.formatting import (
    ACCOUNT_TYPE_LABELS,
    KAKEIBO_GROUP_LABELS,
    format_date,
    format_period,
)
from money_console.presentation.help import open_help
from money_console.presentation.matrix_effects import ConsoleHeading
from money_console.presentation.month_shadows import MonthShadows
from money_console.presentation.movement_dialog import MovementLookups
from money_console.presentation.palettes import Tone
from money_console.presentation.task_runner import LatestTask, TaskRunner
from money_console.presentation.transfer_dialog import (
    CardPayment,
    TransferDialog,
    payment_accounts,
)
from money_console.presentation.widgets import (
    Column,
    EmptyState,
    FormDialog,
    PrimaryButton,
    RecordTable,
    confirm,
    show_failure,
)

ACCESSES = ("Access",)  # The history of who signed in, instead of the one of the records.


class Page(QWidget):
    """A section of the main window that refreshes its data each time it is shown."""

    title = ""
    help_topic = ""
    notified = Signal(str)
    section_requested = Signal(str)
    history_requested = Signal(str, int)
    activity_requested = Signal(object)
    history_types: tuple[str, ...] = ()
    """What its history shows; by default, everything."""

    def __init__(self, context: AppContext, runner: TaskRunner, parent: QWidget) -> None:
        super().__init__(parent)
        self._context = context
        self._runner = runner
        self._loading = LatestTask(runner, self, self._show_failure)

        self.page_layout = QVBoxLayout(self)
        self.page_layout.setContentsMargins(20, 16, 20, 16)
        self.page_layout.setSpacing(12)
        self.help_button = QPushButton("Ayuda", self)
        self.help_button.setToolTip("Cómo usar esta sección (F1)")
        self.help_button.clicked.connect(self.open_help)
        self.history_button = QPushButton("Historial", self)
        self.history_button.setToolTip("Qué se ha creado, cambiado o eliminado")
        self.history_button.clicked.connect(
            lambda: self.activity_requested.emit(self.history_types)
        )
        header = QHBoxLayout()
        header.addWidget(ConsoleHeading(self.title, self), 1)
        shadows = MonthShadows(self)
        shadows.use_pictures(context.paths.config_dir / "sombras")
        header.addWidget(shadows)
        header.addWidget(self.history_button)
        header.addWidget(self.help_button)
        self.page_layout.addLayout(header)

    def open_help(self) -> None:
        open_help(self.window(), self.help_topic)

    @property
    def services(self) -> AppServices:
        # Read from the context each time: changing the settings rebuilds the services.
        services = self._context.services
        if services is None:
            raise RuntimeError("Pages require a working database connection.")
        return services

    def reload(self) -> None:
        raise NotImplementedError

    def showEvent(self, event: QShowEvent) -> None:  # noqa: N802
        super().showEvent(event)
        if not event.spontaneous():
            self.reload()

    def run(self, operation: Callable[[], Any], on_success: Callable[[Any], None]) -> None:
        self._runner.run(operation, on_success, self._show_failure, owner=self)

    def load(self, operation: Callable[[], Any], on_success: Callable[[Any], None]) -> None:
        """Like run(), but a newer load makes the results of older ones irrelevant."""
        self._loading.run(operation, on_success)

    def open_form(self, dialog: FormDialog, message: str) -> None:
        def completed(_result: object) -> None:
            self.notified.emit(message)
            self.reload()

        dialog.completed.connect(completed)
        dialog.open()

    def pay_card(self, card_id: int, amount: Money | None) -> None:
        """Open the transfer that pays a credit card, already filled in."""
        services = self.services

        def open_dialog(lookups: MovementLookups) -> None:
            if not payment_accounts(lookups, card_id)[0]:
                self.explain_missing("una cuenta activa con dinero tuyo", "Cuentas")
                return
            dialog = TransferDialog(
                services.transfers,
                self._runner,
                self,
                lookups,
                self._context.settings,
                payment=CardPayment(card_id, amount),
            )
            self.open_form(dialog, "Pago registrado")

        self.run(lambda: MovementLookups.load(services), open_dialog)

    def explain_missing(self, what: str, section: str) -> None:
        """Offer to go where the user can create what a form needs."""
        if confirm(self, "Falta un dato", f"Primero necesitas {what}.", f"Ir a {section}"):
            self.section_requested.emit(section)

    def _show_failure(self, exc: Exception) -> None:
        show_failure(self, exc)


class MonthlyPage(Page):
    """A page about one month, with buttons to move between months."""

    def __init__(self, context: AppContext, runner: TaskRunner, parent: QWidget) -> None:
        super().__init__(context, runner, parent)
        self.period = Period.current()
        self.previous_button = QPushButton("Mes anterior", self)
        self.period_label = QLabel(format_period(self.period), self)
        self.next_button = QPushButton("Mes siguiente", self)
        self.current_button = QPushButton("Mes actual", self)
        navigation = QHBoxLayout()
        for widget in (
            self.previous_button,
            self.period_label,
            self.next_button,
            self.current_button,
        ):
            navigation.addWidget(widget)
        navigation.addStretch()
        self.page_layout.addLayout(navigation)
        self.previous_button.clicked.connect(lambda: self.show_period(self.period.shift(-1)))
        self.next_button.clicked.connect(lambda: self.show_period(self.period.shift(1)))
        self.current_button.clicked.connect(lambda: self.show_period(Period.current()))

    def show_period(self, period: Period) -> None:
        self.period = period
        self.period_label.setText(format_period(period))
        self.reload()


class CatalogPage[T: (AccountDTO, CategoryDTO, TagDTO)](Page):
    """List of entities that can be created, edited, deactivated and reactivated."""

    columns: Sequence[Column]
    new_text = ""
    empty_text = ""

    def __init__(self, context: AppContext, runner: TaskRunner, parent: QWidget) -> None:
        super().__init__(context, runner, parent)
        self.toolbar = QHBoxLayout()
        self.new_button = PrimaryButton(self.new_text, self)
        self.edit_button = QPushButton("Editar", self)
        self.toggle_button = QPushButton("Desactivar", self)
        self.inactive_check = QCheckBox("Mostrar inactivas", self)
        for button in (self.new_button, self.edit_button, self.toggle_button):
            self.toolbar.addWidget(button)
        self.toolbar.addStretch()
        self.toolbar.addWidget(self.inactive_check)
        self.page_layout.addLayout(self.toolbar)

        self.table: RecordTable[T] = RecordTable(
            self.columns, stretch=0, is_muted=lambda record: not record.is_active, parent=self
        )
        self.page_layout.addWidget(self.table)
        self.empty_state = EmptyState(self.empty_text, self, *self.empty_actions())
        self.empty_state.hide()
        self.page_layout.addWidget(self.empty_state, 1)

        self.new_button.clicked.connect(lambda: self.open_editor(None))
        self.edit_button.clicked.connect(self._edit_selected)
        self.toggle_button.clicked.connect(self._toggle_selected)
        self.inactive_check.toggled.connect(self.reload)
        self.table.doubleClicked.connect(self._edit_selected)
        self.table.set_actions(self.edit_button, self.toggle_button)
        self.table.set_history(lambda r: self.history_requested.emit(self.audited_as, r.id))
        self.table.selection_changed.connect(self._sync_buttons)
        self._sync_buttons()

    @property
    def service(self) -> Any:
        raise NotImplementedError

    def create_editor(self, record: T | None) -> FormDialog:
        raise NotImplementedError

    def empty_actions(self) -> tuple[tuple[str, Callable[[], object]], ...]:
        return ((self.new_text, lambda: self.open_editor(None)),)

    def reload(self) -> None:
        service, active_only = self.service, not self.inactive_check.isChecked()
        self.load(lambda: service.list_all(active_only=active_only), self._show_records)

    def open_editor(self, record: T | None) -> None:
        self.open_form(self.create_editor(record), "Cambios guardados")

    def _show_records(self, records: Sequence[T]) -> None:
        self.table.set_records(records)
        self.table.setVisible(bool(records))
        self.empty_state.setVisible(not records)

    def _sync_buttons(self) -> None:
        record = self.table.selected()
        self.edit_button.setEnabled(record is not None)
        self.toggle_button.setEnabled(record is not None)
        active = record is None or record.is_active
        self.toggle_button.setText("Desactivar" if active else "Reactivar")

    def _edit_selected(self) -> None:
        record = self.table.selected()
        if record is not None:
            self.open_editor(record)

    def _toggle_selected(self) -> None:
        record = self.table.selected()
        if record is None:
            return
        if record.is_active and not confirm(
            self,
            "Desactivar",
            f"¿Desactivar «{record.name}»?\n\n"
            "Se conservará en el historial, pero no podrás usarla en movimientos nuevos.",
            "Desactivar",
        ):
            return
        action = self.service.deactivate if record.is_active else self.service.reactivate
        message = "Desactivada" if record.is_active else "Reactivada"
        self.run(lambda: action(record.id), lambda _result: self._finish_toggle(message))

    def _finish_toggle(self, message: str) -> None:
        self.notified.emit(message)
        self.reload()


def _state(record: AccountDTO | CategoryDTO | TagDTO) -> str:
    return "Activa" if record.is_active else "Inactiva"


class AccountsPage(CatalogPage[AccountDTO]):
    title = "Cuentas"
    help_topic = "cuentas"
    history_types = ("Account",)
    audited_as = "Account"
    new_text = "Nueva cuenta"
    empty_text = (
        "Una cuenta es cualquier lugar donde tienes o debes dinero: tu cuenta del banco, "
        "la billetera o una tarjeta. Crea la primera para empezar a registrar movimientos."
    )
    columns = (
        Column("Nombre", lambda a: a.name),
        Column("Tipo", lambda a: ACCOUNT_TYPE_LABELS[a.account_type]),
        Column("Saldo inicial", lambda a: str(a.initial_balance), numeric=True),
        Column("Desde", lambda a: format_date(a.initial_balance_date)),
        Column(
            "Saldo actual",
            lambda a: str(a.balance),
            numeric=True,
            color=lambda a: Tone.NEGATIVE if a.balance.is_negative else None,
        ),
        Column("Estado", _state),
    )

    def __init__(self, context: AppContext, runner: TaskRunner, parent: QWidget) -> None:
        super().__init__(context, runner, parent)
        self.card_panel = CardPanel(self)
        self.page_layout.addWidget(self.card_panel)
        self.page_layout.setStretchFactor(self.table, 1)
        self.card_panel.pay_requested.connect(self._pay_card)
        self.card_panel.statements_requested.connect(self._show_statements)
        self.table.selection_changed.connect(
            lambda: self.card_panel.show_card(self.table.records, self.table.selected())
        )

    @property
    def service(self) -> Any:
        return self.services.accounts

    def _pay_card(self, card: AccountDTO) -> None:
        to_pay = card.card_status.to_pay
        self.pay_card(card.id, to_pay if to_pay.is_positive else None)

    def _show_statements(self, card: AccountDTO) -> None:
        StatementDialog(self.services.cards, self._runner, self, card).open()

    def create_editor(self, record: AccountDTO | None) -> FormDialog:
        currency = CurrencyUnit(self._context.settings.general.base_currency)
        return AccountDialog(self.service, self._runner, self, record, default_currency=currency)


class CategoriesPage(CatalogPage[CategoryDTO]):
    title = "Categorías"
    help_topic = "categorias"
    history_types = ("Category", "Tag")
    audited_as = "Category"
    new_text = "Nueva categoría"
    empty_text = (
        "Las categorías dicen en qué gastas y pertenecen a uno de los cuatro grupos Kakeibo. "
        "Empieza con las sugeridas o crea las tuyas."
    )
    columns = (
        Column("Nombre", lambda c: c.name),
        Column("Grupo Kakeibo", lambda c: KAKEIBO_GROUP_LABELS[c.kakeibo_group]),
        Column("Estado", _state),
    )

    def __init__(self, context: AppContext, runner: TaskRunner, parent: QWidget) -> None:
        super().__init__(context, runner, parent)
        self.seed_button = QPushButton("Agregar sugeridas", self)
        self.toolbar.insertWidget(3, self.seed_button)
        self.seed_button.clicked.connect(self._apply_seed)

    @property
    def service(self) -> Any:
        return self.services.categories

    def empty_actions(self) -> tuple[tuple[str, Callable[[], object]], ...]:
        return (("Agregar sugeridas", self._apply_seed), *super().empty_actions())

    def create_editor(self, record: CategoryDTO | None) -> FormDialog:
        return CategoryDialog(self.service, self._runner, self, record)

    def _apply_seed(self) -> None:
        if confirm(
            self,
            "Categorías sugeridas",
            "Se agregarán las categorías Kakeibo sugeridas que falten. "
            "Las que ya tienes no cambiarán.",
            "Agregar",
        ):
            self.run(self.service.apply_base_seed, self._finish_seed)

    def _finish_seed(self, result: Any) -> None:
        QMessageBox.information(
            self,
            "Categorías sugeridas",
            f"Agregadas: {result.created}. Ya existían: {result.existing}.",
        )
        self.reload()


class TagsPage(CatalogPage[TagDTO]):
    title = "Etiquetas"
    help_topic = "etiquetas"
    history_types = ("Category", "Tag")
    audited_as = "Tag"
    new_text = "Nueva etiqueta"
    empty_text = (
        "Las etiquetas son opcionales. Sirven para reunir movimientos de distintas "
        "categorías, como los de un viaje o un proyecto."
    )
    columns = (Column("Nombre", lambda t: t.name), Column("Estado", _state))

    @property
    def service(self) -> Any:
        return self.services.tags

    def create_editor(self, record: TagDTO | None) -> FormDialog:
        return TagDialog(self.service, self._runner, self, record)
