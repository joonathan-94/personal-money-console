from __future__ import annotations

from collections.abc import Callable
from datetime import date
from typing import Any

from PySide6.QtWidgets import QLabel, QLineEdit, QWidget

from money_console.application import RateService
from money_console.domain.enums import CurrencyUnit
from money_console.presentation.formatting import CURRENCY_LABELS
from money_console.presentation.task_runner import TaskRunner
from money_console.presentation.widgets import AmountEdit, ChoiceBox, DateEdit, FormDialog

RATE_TYPE_LABELS = {unit: CURRENCY_LABELS[unit] for unit in (CurrencyUnit.USD, CurrencyUnit.UF)}


class ManualRateDialog(FormDialog):
    help_topic = "tasas"

    def __init__(
        self,
        service: RateService,
        runner: TaskRunner,
        parent: QWidget,
        rate_type: CurrencyUnit = CurrencyUnit.USD,
        effective_date: date | None = None,
    ) -> None:
        super().__init__("Ingresar tasa", runner, parent)
        self._service = service
        self.type_box = ChoiceBox(RATE_TYPE_LABELS, self)
        self.type_box.set_value(rate_type)
        self.value_edit = AmountEdit(self, placeholder="950,50")
        self.date_edit = DateEdit(effective_date, self)
        self.source_edit = QLineEdit("Ingreso manual", self)
        self.source_edit.setMaxLength(120)
        self.form.addRow("Moneda:", self.type_box)
        self.form.addRow("Valor en CLP:", self.value_edit)
        self.form.addRow("Vigente desde:", self.date_edit)
        self.form.addRow("Fuente:", self.source_edit)

    def build_operation(self) -> Callable[[], Any]:
        rate_type = self.type_box.value()
        value = self.value_edit.value()
        effective_date = self.date_edit.value()
        source = self.source_edit.text()
        return lambda: self._service.register_manual(rate_type, value, effective_date, source)


class FetchRateDialog(FormDialog):
    """Asks what to query; it stores nothing, only returns the fetched value."""

    help_topic = "tasas"

    def __init__(
        self, service: RateService, runner: TaskRunner, parent: QWidget, provider_url: str
    ) -> None:
        super().__init__("Consultar tasa en línea", runner, parent, accept_text="Consultar")
        self._service = service
        self.type_box = ChoiceBox(RATE_TYPE_LABELS, self)
        self.date_edit = DateEdit(parent=self)
        notice = QLabel(
            f"Se hará una consulta por Internet a {provider_url}. "
            "Solo se envían la moneda y la fecha. Podrás revisar el valor antes de guardarlo.",
            self,
        )
        notice.setWordWrap(True)
        self.form.addRow("Moneda:", self.type_box)
        self.form.addRow("Fecha:", self.date_edit)
        self.form.addRow(notice)

    def build_operation(self) -> Callable[[], Any]:
        rate_type, target_date = self.type_box.value(), self.date_edit.value()
        return lambda: self._service.fetch_external(rate_type, target_date)
