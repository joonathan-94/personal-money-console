from __future__ import annotations

from decimal import Decimal

from PySide6.QtCore import QEasingCurve, QVariantAnimation
from PySide6.QtGui import QFont
from PySide6.QtWidgets import QFrame, QLabel, QVBoxLayout, QWidget

from money_console.domain.money import Money, round_to_unit
from money_console.presentation.motion import motion
from money_console.presentation.theme import Tone, ToneLabel

COUNT_MS = 600


class StatTile(QFrame):
    """One figure of the month. A new amount counts up from the previous one."""

    def __init__(self, title: str, parent: QWidget) -> None:
        super().__init__(parent)
        self.setFrameShape(QFrame.Shape.StyledPanel)
        layout = QVBoxLayout(self)
        layout.setSpacing(2)
        self.title_label = QLabel(title, self)
        self.value_label = QLabel("—", self)
        font = QFont()  # The family stays inherited, so it follows the theme.
        font.setPointSizeF(font.pointSizeF() * 1.7)
        font.setWeight(QFont.Weight.DemiBold)
        self.value_label.setFont(font)
        self.detail_label = ToneLabel(parent=self)
        for label in (self.title_label, self.value_label, self.detail_label):
            layout.addWidget(label)
        layout.addStretch()
        self._amount: Money | None = None
        self._start = Decimal(0)
        self._counter = QVariantAnimation(self)
        self._counter.setStartValue(0.0)
        self._counter.setEndValue(1.0)
        self._counter.setDuration(COUNT_MS)
        self._counter.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._counter.valueChanged.connect(self._count)

    def show_value(self, amount: Money, detail: str, tone: Tone | None = None) -> None:
        previous = self._amount
        self._amount = amount
        self.detail_label.setText(detail)
        self.detail_label.set_tone(tone)
        self.setAccessibleName(f"{self.title_label.text()}: {amount}")
        self._counter.stop()
        if amount == previous or not motion().enabled or not self.isVisible():
            self.value_label.setText(str(amount))
            return
        same_unit = previous is not None and previous.unit is amount.unit
        self._start = previous.amount if same_unit else Decimal(0)
        self._counter.start()

    def show_text(self, text: str, detail: str, tone: Tone | None = None) -> None:
        """Show something that is not money, or a dash while there is nothing to show."""
        self._counter.stop()
        self._amount = None
        self.value_label.setText(text)
        self.detail_label.setText(detail)
        self.detail_label.set_tone(tone)
        self.setAccessibleName(f"{self.title_label.text()}: {text}")

    def _count(self, progress: float) -> None:
        amount = self._amount
        value = self._start + (amount.amount - self._start) * Decimal(str(progress))
        self.value_label.setText(str(Money(round_to_unit(value, amount.unit), amount.unit)))
