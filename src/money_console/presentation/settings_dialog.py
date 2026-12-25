from __future__ import annotations

from collections.abc import Callable
from typing import Any
from urllib.parse import urlsplit

from PySide6.QtWidgets import QCheckBox, QLabel, QLineEdit, QSpinBox, QWidget

from money_console.bootstrap import AppContext
from money_console.config.settings import save_preferences
from money_console.domain.enums import CurrencyUnit, MovementKind
from money_console.presentation.formatting import CURRENCY_LABELS, InputError
from money_console.presentation.movement_dialog import MovementLookups
from money_console.presentation.task_runner import TaskRunner
from money_console.presentation.widgets import ChoiceBox, FormDialog


class SettingsDialog(FormDialog):
    """Edits preferences and returns the resulting settings once they are stored."""

    def __init__(
        self, context: AppContext, runner: TaskRunner, parent: QWidget, lookups: MovementLookups
    ) -> None:
        super().__init__("Ajustes", runner, parent)
        self._context = context
        settings = context.settings

        self.currency_box = ChoiceBox(CURRENCY_LABELS, self)
        self.currency_box.set_value(CurrencyUnit(settings.general.base_currency))
        self.account_box = ChoiceBox(
            {None: "Primera en la moneda base"} | lookups.accounts_for(MovementKind.EXPENSE), self
        )
        self.account_box.set_value(settings.ui.default_account_id)
        self.category_box = ChoiceBox(
            {None: "Preguntar siempre"} | lookups.active_categories(), self
        )
        self.category_box.set_value(settings.ui.default_category_id)
        self.threshold_spin = QSpinBox(self)
        self.threshold_spin.setRange(1, 100)
        self.threshold_spin.setSuffix(" % de uso")
        self.threshold_spin.setValue(settings.budgets.alert_threshold_percent)
        self.animations_check = QCheckBox("Mostrar animaciones", self)
        self.animations_check.setChecked(settings.ui.animations)
        self.external_check = QCheckBox("Permitir consultar tasas por Internet", self)
        self.external_check.setChecked(settings.network.external_rates_enabled)
        self.url_edit = QLineEdit(settings.network.rate_provider_url, self)
        self.timeout_spin = QSpinBox(self)
        self.timeout_spin.setRange(1, 60)
        self.timeout_spin.setSuffix(" s")
        self.timeout_spin.setValue(settings.network.rate_query_timeout_seconds)

        self.form.addRow("Moneda base:", self.currency_box)
        self.form.addRow("Formato de montos:", QLabel("$1.234.567 · USD 1.234,56", self))
        self.form.addRow("Cuenta para registro rápido:", self.account_box)
        self.form.addRow("Categoría para gastos:", self.category_box)
        self.form.addRow("Avisar en presupuestos desde:", self.threshold_spin)
        self.form.addRow("Tema Matrix RGB:", self.animations_check)
        self.form.addRow("Tasas en línea:", self.external_check)
        self.form.addRow("Servicio de tasas:", self.url_edit)
        self.form.addRow("Tiempo máximo de espera:", self.timeout_spin)

        self.external_check.toggled.connect(self._sync_network_fields)
        self._sync_network_fields(self.external_check.isChecked())

    def _sync_network_fields(self, enabled: bool) -> None:
        self.url_edit.setEnabled(enabled)
        self.timeout_spin.setEnabled(enabled)

    def build_operation(self) -> Callable[[], Any]:
        url = self.url_edit.text().strip()
        parts = urlsplit(url)
        if parts.scheme not in ("http", "https") or not parts.netloc:
            raise InputError("La dirección del servicio de tasas debe comenzar con https://")
        changes = {
            "general": {"base_currency": self.currency_box.value().value},
            "network": {
                "external_rates_enabled": self.external_check.isChecked(),
                "rate_provider_url": url,
                "rate_query_timeout_seconds": self.timeout_spin.value(),
            },
            "budgets": {"alert_threshold_percent": self.threshold_spin.value()},
            "ui": {
                "animations": self.animations_check.isChecked(),
                "default_account_id": self.account_box.value(),
                "default_category_id": self.category_box.value(),
            },
        }
        config_file, settings = self._context.paths.config_file, self._context.settings
        return lambda: save_preferences(config_file, settings, changes)
