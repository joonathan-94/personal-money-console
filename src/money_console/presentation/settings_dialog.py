from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from PySide6.QtWidgets import (
    QCheckBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QWidget,
)

from money_console.bootstrap import AppContext
from money_console.config.settings import save_preferences
from money_console.domain.enums import CurrencyUnit, MovementKind
from money_console.domain.user import Role
from money_console.presentation.formatting import CURRENCY_LABELS, InputError
from money_console.presentation.movement_dialog import MovementLookups
from money_console.presentation.task_runner import TaskRunner
from money_console.presentation.widgets import ChoiceBox, FormDialog, NumberEdit, Tabs

BACKUP_FREQUENCY_LABELS = {"daily": "Cada día", "weekly": "Cada semana", "never": "Nunca"}


class SettingsDialog(FormDialog):
    """Edits preferences and returns the resulting settings once they are stored."""

    help_topic = "ajustes"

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
        self.threshold_spin = NumberEdit(1, 100, settings.budgets.alert_threshold_percent, self)
        self.threshold_spin.setSuffix(" % de uso")
        self.lock_spin = NumberEdit(0, 240, settings.security.lock_minutes, self)
        self.lock_spin.setSuffix(" minutos")
        self.lock_spin.setSpecialValueText("Nunca")
        self.suggestions_check = QCheckBox("Completar datos y avisar de posibles errores", self)
        self.suggestions_check.setChecked(settings.ui.suggestions)
        self.animations_check = QCheckBox("Mostrar animaciones", self)
        self.animations_check.setChecked(settings.ui.animations)
        self.external_check = QCheckBox("Permitir consultar tasas por Internet", self)
        self.external_check.setChecked(settings.network.external_rates_enabled)
        self.url_edit = QLineEdit(settings.network.rate_provider_url, self)
        self.timeout_spin = NumberEdit(1, 60, settings.network.rate_query_timeout_seconds, self)
        self.timeout_spin.setSuffix(" s")

        self.frequency_box = ChoiceBox(BACKUP_FREQUENCY_LABELS, self)
        self.frequency_box.set_value(settings.backups.frequency)
        self.keep_spin = NumberEdit(1, 100, settings.backups.keep, self)
        self.keep_spin.setPrefix("Las últimas ")
        self._default_folder = str(context.paths.automatic_backup_dir)
        self.folder_edit = QLineEdit(self)
        self.folder_edit.setReadOnly(True)
        self._set_folder(settings.backups.folder or self._default_folder)
        self.folder_button = QPushButton("Cambiar…", self)
        self.folder_button.clicked.connect(self._choose_folder)
        self.default_folder_button = QPushButton("Usar la inicial", self)
        self.default_folder_button.clicked.connect(lambda: self._set_folder(self._default_folder))
        folder_buttons = QHBoxLayout()
        folder_buttons.addWidget(self.folder_button)
        folder_buttons.addWidget(self.default_folder_button)
        folder_buttons.addStretch()
        backup_note = QLabel(
            "Se crean al abrir la aplicación si hubo cambios. No están cifrados. Una carpeta en "
            "otro disco también te protege si falla este.",
            self,
        )
        backup_note.setWordWrap(True)

        self.tabs = Tabs(self)
        self.form.addRow(self.tabs)
        general = self._add_tab("General")
        general.addRow("Moneda base:", self.currency_box)
        general.addRow("Formato de montos:", QLabel("$1.234.567 · USD 1.234,56", self))
        general.addRow("Cuenta para registro rápido:", self.account_box)
        general.addRow("Categoría para gastos:", self.category_box)
        general.addRow("Al registrar movimientos:", self.suggestions_check)
        general.addRow("Avisar en presupuestos desde:", self.threshold_spin)
        general.addRow("Animaciones:", self.animations_check)
        general.addRow("Bloquear sin uso tras:", self.lock_spin)
        # The rules of locking and the connection to the rate service are of the system.
        user = context.user
        self._can_edit_system = user is None or user.role is Role.ADMIN
        general.setRowVisible(self.lock_spin, self._can_edit_system)
        backups = self._add_tab("Respaldos")
        backups.addRow("Respaldo automático:", self.frequency_box)
        backups.addRow("Copias que se conservan:", self.keep_spin)
        backups.addRow("Carpeta:", self.folder_edit)
        backups.addRow("", folder_buttons)
        backups.addRow(backup_note)
        rates = self._add_tab("Tasas")
        rates.addRow("Tasas en línea:", self.external_check)
        rates.addRow("Servicio de tasas:", self.url_edit)
        rates.addRow("Tiempo máximo de espera:", self.timeout_spin)
        self.tabs.setTabVisible(self.tabs.count() - 1, self._can_edit_system)

        self.external_check.toggled.connect(self._sync_network_fields)
        self._sync_network_fields(self.external_check.isChecked())

    def _add_tab(self, title: str) -> QFormLayout:
        tab = QWidget(self.tabs)
        form = QFormLayout(tab)
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.ExpandingFieldsGrow)
        self.tabs.addTab(tab, title)
        return form

    def _choose_folder(self) -> None:
        folder = QFileDialog.getExistingDirectory(
            self, "Carpeta de los respaldos automáticos", self.folder_edit.text()
        )
        if folder:
            self._set_folder(str(Path(folder)))

    def _set_folder(self, folder: str) -> None:
        self.folder_edit.setText(folder)
        self.folder_edit.setToolTip(folder)
        self.folder_edit.setCursorPosition(0)

    def _sync_network_fields(self, enabled: bool) -> None:
        self.url_edit.setEnabled(enabled)
        self.timeout_spin.setEnabled(enabled)

    def build_operation(self) -> Callable[[], Any]:
        url = self.url_edit.text().strip()
        parts = urlsplit(url)
        if parts.scheme not in ("http", "https") or not parts.netloc:
            self.tabs.setCurrentWidget(self.url_edit.parentWidget())
            raise InputError(
                "La dirección del servicio de tasas debe comenzar con https://", self.url_edit
            )
        folder = self.folder_edit.text()
        changes = {
            "general": {"base_currency": self.currency_box.value().value},
            "network": {
                "external_rates_enabled": self.external_check.isChecked(),
                "rate_provider_url": url,
                "rate_query_timeout_seconds": self.timeout_spin.value(),
            },
            "backups": {
                "frequency": self.frequency_box.value(),
                "keep": self.keep_spin.value(),
                "folder": None if folder == self._default_folder else folder,
            },
            "budgets": {"alert_threshold_percent": self.threshold_spin.value()},
            "security": {"lock_minutes": self.lock_spin.value()},
            "ui": {
                "suggestions": self.suggestions_check.isChecked(),
                "animations": self.animations_check.isChecked(),
                "default_account_id": self.account_box.value(),
                "default_category_id": self.category_box.value(),
            },
        }
        if not self._can_edit_system:
            del changes["network"], changes["security"]
        paths, settings = self._context.paths, self._context.settings
        return lambda: save_preferences(
            paths.config_file, settings, changes, system_file=paths.system_config_file
        )
