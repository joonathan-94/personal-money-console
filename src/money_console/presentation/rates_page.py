from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date

from PySide6.QtWidgets import QGroupBox, QHBoxLayout, QLabel, QPushButton, QWidget

from money_console.application.dto import ConversionDTO, ExchangeRateDTO
from money_console.application.ports import RateFetchResult
from money_console.bootstrap import AppContext
from money_console.domain.enums import CurrencyUnit
from money_console.domain.money import Money
from money_console.presentation.errors import EXPECTED_ERRORS, error_message
from money_console.presentation.formatting import CURRENCY_LABELS, format_date, format_decimal
from money_console.presentation.pages import Page
from money_console.presentation.palettes import Tone
from money_console.presentation.rate_dialogs import (
    RATE_TYPE_LABELS,
    FetchRateDialog,
    ManualRateDialog,
)
from money_console.presentation.task_runner import TaskRunner
from money_console.presentation.theme import ToneLabel
from money_console.presentation.widgets import (
    AmountEdit,
    ChoiceBox,
    Column,
    DateEdit,
    PrimaryButton,
    RecordTable,
    confirm,
)

# A daily rate adds up to thousands of rows, which would make the window slow.
MAX_SHOWN_RATES = 500


@dataclass(frozen=True, slots=True)
class _RatesView:
    history: Sequence[ExchangeRateDTO]
    current: Sequence[ExchangeRateDTO]


class RatesPage(Page):
    title = "Tasas"
    help_topic = "tasas"
    history_types = ("ExchangeRate",)

    def __init__(self, context: AppContext, runner: TaskRunner, parent: QWidget) -> None:
        super().__init__(context, runner, parent)
        toolbar = QHBoxLayout()
        self.manual_button = PrimaryButton("Ingresar tasa", self)
        self.fetch_button = QPushButton("Consultar en línea…", self)
        self.type_filter = ChoiceBox({None: "Todas las monedas"} | RATE_TYPE_LABELS, self)
        toolbar.addWidget(self.manual_button)
        toolbar.addWidget(self.fetch_button)
        toolbar.addStretch()
        toolbar.addWidget(self.type_filter)
        self.page_layout.addLayout(toolbar)

        self.current_label = QLabel(self)
        self.current_label.setWordWrap(True)
        self.page_layout.addWidget(self.current_label)

        self.table: RecordTable[ExchangeRateDTO] = RecordTable(
            (
                Column("Moneda", lambda r: r.rate_type.value),
                Column("Valor en CLP", lambda r: f"${format_decimal(r.value_clp, 2)}", True),
                Column("Vigente desde", lambda r: format_date(r.effective_date)),
                Column("Registrada", lambda r: format_date(r.fetched_at.astimezone())),
                Column("Fuente", lambda r: r.source),
                Column("Origen", lambda r: "Manual" if r.is_manual else "En línea"),
            ),
            stretch=4,
            parent=self,
        )
        self.page_layout.addWidget(self.table)
        self.limit_label = ToneLabel(
            Tone.MUTED, f"Se muestran las {MAX_SHOWN_RATES} tasas más recientes.", self
        )
        self.limit_label.hide()
        self.page_layout.addWidget(self.limit_label)
        self.page_layout.addWidget(self._build_converter())

        self.manual_button.clicked.connect(lambda: self.open_manual_form())
        self.fetch_button.clicked.connect(self.open_fetch_form)
        self.type_filter.currentIndexChanged.connect(self.reload)

    def _build_converter(self) -> QGroupBox:
        box = QGroupBox("Convertir", self)
        layout = QHBoxLayout(box)
        self.amount_edit = AmountEdit(box)
        self.source_box = ChoiceBox(CURRENCY_LABELS, box)
        self.target_box = ChoiceBox(CURRENCY_LABELS, box)
        self.target_box.set_value(CurrencyUnit.USD)
        self.on_date_edit = DateEdit(parent=box)
        self.convert_button = QPushButton("Convertir", box)
        self.result_label = QLabel(box)
        self.result_label.setWordWrap(True)
        for widget in (self.amount_edit, self.source_box, QLabel("a", box), self.target_box):
            layout.addWidget(widget)
        layout.addWidget(QLabel("con la tasa del", box))
        layout.addWidget(self.on_date_edit)
        layout.addWidget(self.convert_button)
        layout.addWidget(self.result_label, 1)
        self.convert_button.clicked.connect(self._convert)
        self.amount_edit.returnPressed.connect(self._convert)
        return box

    def reload(self) -> None:
        service, rate_type = self.services.rates, self.type_filter.value()
        self.fetch_button.setEnabled(service.external_rates_enabled)
        self.fetch_button.setToolTip(
            "" if service.external_rates_enabled else "Actívala en Archivo > Ajustes"
        )

        def query() -> _RatesView:
            today = date.today()
            effective = (service.get_effective(unit, today) for unit in RATE_TYPE_LABELS)
            return _RatesView(
                history=service.list_all(rate_type=rate_type, limit=MAX_SHOWN_RATES + 1),
                current=[rate for rate in effective if rate is not None],
            )

        self.load(query, self._show_rates)

    def open_manual_form(
        self, rate_type: CurrencyUnit = CurrencyUnit.USD, effective_date: date | None = None
    ) -> None:
        dialog = ManualRateDialog(
            self.services.rates, self._runner, self, rate_type, effective_date
        )
        self.open_form(dialog, "Tasa registrada")

    def open_fetch_form(self) -> None:
        service = self.services.rates
        url = self._context.settings.network.rate_provider_url
        dialog = FetchRateDialog(service, self._runner, self, url)
        manual_button = dialog.buttons.addButton(
            "Ingresar manualmente", dialog.buttons.ButtonRole.ActionRole
        )

        def switch_to_manual() -> None:
            rate_type, target_date = dialog.type_box.value(), dialog.date_edit.value()
            dialog.reject()
            self.open_manual_form(rate_type, target_date)

        manual_button.clicked.connect(switch_to_manual)
        dialog.completed.connect(self._review_fetched)
        dialog.open()

    def _review_fetched(self, result: RateFetchResult) -> None:
        if confirm(
            self,
            "Tasa obtenida",
            f"1 {result.rate_type.value} = ${format_decimal(result.value_clp, 2)}\n"
            f"Fecha: {format_date(result.effective_date)}\nFuente: {result.source}\n\n"
            "¿Guardar esta tasa?",
            "Guardar",
        ):
            service = self.services.rates
            self.run(lambda: service.register_fetched(result), self._finish_register)

    def _finish_register(self, _result: ExchangeRateDTO) -> None:
        self.notified.emit("Tasa registrada")
        self.reload()

    def _show_rates(self, view: _RatesView) -> None:
        self.table.set_records(view.history[:MAX_SHOWN_RATES])
        self.limit_label.setVisible(len(view.history) > MAX_SHOWN_RATES)
        if view.current:
            rates = " · ".join(
                f"1 {rate.rate_type.value} = ${format_decimal(rate.value_clp, 2)} "
                f"({format_date(rate.effective_date)}, {rate.source})"
                for rate in view.current
            )
            self.current_label.setText(f"Vigente hoy: {rates}")
        else:
            self.current_label.setText(
                "Aún no hay tasas. Solo las necesitas si usas dólares o UF: ingresa el valor "
                "del día o consúltalo en línea."
            )

    def _convert(self) -> None:
        service, target = self.services.rates, self.target_box.value()
        on_date = self.on_date_edit.value()
        try:
            amount = Money(self.amount_edit.value(), self.source_box.value())
        except EXPECTED_ERRORS as exc:
            self.result_label.setText(error_message(exc))
            return
        self._runner.run(
            lambda: service.convert(amount, target, on_date),
            self._show_conversion,
            lambda exc: self.result_label.setText(error_message(exc)),
            owner=self,
        )

    def _show_conversion(self, result: ConversionDTO) -> None:
        self.result_label.setText(
            f"{result.original} = {result.converted}\n"
            f"Tasa del {format_date(result.rate.effective_date)}: "
            f"${format_decimal(result.rate.value_clp, 2)}"
        )
