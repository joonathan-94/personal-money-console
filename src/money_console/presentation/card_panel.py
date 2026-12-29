"""What a credit card asks for, below the accounts, and the detail of its statements."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QAbstractItemView,
    QDialog,
    QDialogButtonBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from money_console.application import CardService
from money_console.application.dto import AccountDTO, StatementDTO, StatementLineDTO
from money_console.domain.credit_card import CardStatus, CardTerms
from money_console.domain.enums import AccountType
from money_console.domain.period import business_today
from money_console.presentation.formatting import (
    MOVEMENT_KIND_LABELS,
    format_date,
    format_days_left,
    format_decimal,
)
from money_console.presentation.help import add_help_key
from money_console.presentation.palettes import Tone
from money_console.presentation.stat_tile import StatTile
from money_console.presentation.task_runner import Task, TaskRunner
from money_console.presentation.theme import ToneLabel, set_text_factor
from money_console.presentation.widgets import Column, RecordTable, show_failure

STATEMENT_SIZE = QSize(640, 460)


class CardPanel(QFrame):
    """The card chosen in the list or, failing that, the first one with a closing day."""

    pay_requested = Signal(object)
    statements_requested = Signal(object)

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.setObjectName("card")
        self.account: AccountDTO | None = None
        self.title_label = QLabel(self)
        self.hint_label = ToneLabel(Tone.MUTED, parent=self)
        self.statements_button = QPushButton("Ver estados", self)
        self.pay_button = QPushButton("Pagar tarjeta", self)
        self.statements_button.clicked.connect(lambda: self.statements_requested.emit(self.account))
        self.pay_button.clicked.connect(lambda: self.pay_requested.emit(self.account))
        header = QHBoxLayout()
        header.addWidget(self.title_label, 1)
        header.addWidget(self.pay_button)
        header.addWidget(self.statements_button)
        self.pay_tile = StatTile("Por pagar", self)
        self.next_tile = StatTile("Por facturar", self)
        self.limit_tile = StatTile("Cupo disponible", self)
        self.minimum_tile = StatTile("Pago mínimo", self)
        self._tiles = (self.pay_tile, self.next_tile, self.limit_tile, self.minimum_tile)
        tiles = QHBoxLayout()
        for tile in self._tiles:
            tiles.addWidget(tile, 1)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 10, 12, 10)
        layout.setSpacing(8)
        layout.addLayout(header)
        layout.addWidget(self.hint_label)
        layout.addLayout(tiles)
        self.hide()

    def show_card(self, accounts: Sequence[AccountDTO], chosen: AccountDTO | None) -> None:
        cards = [a for a in accounts if a.account_type is AccountType.CREDIT and a.is_active]
        with_terms = (card for card in cards if card.card_status is not None)
        self.account = chosen if chosen in cards else next(with_terms, next(iter(cards), None))
        self.setVisible(self.account is not None)
        if self.account is None:
            return
        self.title_label.setText(self.account.name)
        terms, status = self.account.card, self.account.card_status
        has_terms = terms is not None and status is not None
        self.hint_label.setText(
            "Edita esta tarjeta e indica su día de corte y su día de pago para ver aquí cuánto "
            "pagar y hasta cuándo."
        )
        self.hint_label.setVisible(not has_terms)
        for widget in (*self._tiles, self.statements_button, self.pay_button):
            widget.setVisible(has_terms)
        if has_terms:
            self._show_status(terms, status)

    def _show_status(self, terms: CardTerms, status: CardStatus) -> None:
        days = (status.pay_by - business_today()).days
        if status.to_pay.is_positive:
            self.pay_tile.show_value(
                status.to_pay,
                f"Hasta el {format_date(status.pay_by)}\n{format_days_left(days)}",
                Tone.NEGATIVE if days < 0 else Tone.WARNING if days <= 3 else None,
            )
        else:
            closed = format_date(status.last.closing)
            self.pay_tile.show_value(
                status.to_pay, f"Al día con el estado que cerró el {closed}", Tone.POSITIVE
            )
        later = f"\nY {status.later} en cuotas después" if status.later.is_positive else ""
        self.next_tile.show_value(
            status.next_amount, f"Cierra el {format_date(status.open.closing)}{later}"
        )
        self.limit_tile.setVisible(status.available is not None)
        if status.available is not None:
            self.limit_tile.show_value(
                status.available,
                f"De {terms.credit_limit}",
                Tone.NEGATIVE if status.available.is_negative else None,
            )
        self.minimum_tile.setVisible(status.minimum is not None)
        if status.minimum is not None:
            percent = format_decimal(terms.minimum_percent.normalize())
            self.minimum_tile.show_value(
                status.minimum, f"Aproximado: {percent} % de lo facturado menos lo pagado"
            )
        self.pay_button.setEnabled(status.debt.is_positive)


def _line_text(line: StatementLineDTO) -> str:
    if line.kind is None:
        return "Deuda inicial"
    return line.description or MOVEMENT_KIND_LABELS[line.kind]


class StatementDialog(QDialog):
    """One statement at a time, from the latest that closed."""

    help_topic = "tarjetas"

    def __init__(
        self, service: CardService, runner: TaskRunner, parent: QWidget, account: AccountDTO
    ) -> None:
        super().__init__(parent)
        self._service = service
        self._runner = runner
        self._account = account
        self._shown: StatementDTO | None = None
        self._loading: Task | None = None
        self.setWindowTitle(f"Estados de «{account.name}»")
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        add_help_key(self)
        self.resize(STATEMENT_SIZE.boundedTo(parent.window().size() - QSize(40, 40)))

        self.title_label = QLabel(self)
        set_text_factor(self.title_label, 1.1, QFont.Weight.DemiBold)
        self.dates_label = ToneLabel(Tone.MUTED, parent=self)
        self.previous_button = QPushButton("Anterior", self)
        self.next_button = QPushButton("Siguiente", self)
        header = QHBoxLayout()
        header.addWidget(self.title_label, 1)
        for button, step in ((self.previous_button, -1), (self.next_button, 1)):
            button.setAutoDefault(False)
            button.setEnabled(False)
            button.clicked.connect(lambda _checked=False, s=step: self._turn(s))
            header.addWidget(button)
        self.table: RecordTable[StatementLineDTO] = RecordTable(
            (
                Column("Fecha", lambda line: format_date(line.occurred_on)),
                Column("Detalle", _line_text),
                Column(
                    "Cuota",
                    lambda line: (
                        f"{line.installment} de {line.installments}"
                        if line.installments > 1
                        else ""
                    ),
                ),
                Column(
                    "Monto",
                    lambda line: str(line.amount),
                    numeric=True,
                    color=lambda line: Tone.POSITIVE if line.amount.is_negative else None,
                ),
            ),
            stretch=1,
            empty_text="Este estado no tiene compras ni pagos.",
            parent=self,
        )
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.previous_label = QLabel(self)
        self.total_label = QLabel(self)
        set_text_factor(self.total_label, 1.1, QFont.Weight.DemiBold)
        totals = QHBoxLayout()
        totals.addWidget(self.previous_label, 1)
        totals.addWidget(self.total_label)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close, self)
        buttons.button(QDialogButtonBox.StandardButton.Close).setText("Cerrar")
        buttons.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        layout.setSpacing(10)
        layout.addLayout(header)
        layout.addWidget(self.dates_label)
        layout.addWidget(self.table, 1)
        layout.addLayout(totals)
        layout.addWidget(buttons)
        self.load(None)

    def load(self, day: date | None) -> None:
        if self._loading is not None:
            self._runner.forget(self._loading)
        service, account_id = self._service, self._account.id

        def deliver(statement: StatementDTO) -> None:
            if task is self._loading:  # The user may have already asked for another one.
                self._show(statement)

        task = self._loading = self._runner.run(
            lambda: service.get_statement(account_id, day),
            deliver,
            lambda exc: show_failure(self, exc),
            owner=self,
        )

    def _turn(self, step: int) -> None:
        if self._shown is not None and self._account.card is not None:
            self.load(self._account.card.shift(self._shown.statement, step).closing)

    def _show(self, view: StatementDTO) -> None:
        self._shown = view
        statement = view.statement
        closing, due = format_date(statement.closing), format_date(statement.due)
        if view.is_closed:
            title = f"Cerró el {closing}"
        elif view.previous_balance is None:
            title = f"Cierra el {closing}: solo las cuotas que ya tienes"
        else:
            title = f"Cierra el {closing}: lo que va hasta hoy"
        self.title_label.setText(title)
        self.dates_label.setText(
            f"Compras del {format_date(statement.start)} al {closing} · Se paga hasta el {due}"
        )
        self.table.set_records(view.lines)
        self.table.scrollToTop()
        previous = view.previous_balance
        self.previous_label.setText("" if previous is None else f"Saldo anterior: {previous}")
        self.total_label.setText(f"Total: {view.total}")
        self.previous_button.setEnabled(view.has_previous)
        self.next_button.setEnabled(view.has_next)
