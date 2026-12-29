"""Fields that take advantage of what was registered before, without ever replacing a choice."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from PySide6.QtCore import QModelIndex, Qt, Signal
from PySide6.QtGui import QKeyEvent, QPainter, QPalette, QStandardItem, QStandardItemModel
from PySide6.QtWidgets import (
    QCompleter,
    QLineEdit,
    QStyle,
    QStyledItemDelegate,
    QStyleOptionViewItem,
    QWidget,
)

from money_console.domain.habits import MAX_COMPLETIONS, Habits
from money_console.presentation.theme import COMPLETIONS_NAME
from money_console.presentation.widgets import AmountEdit, ChoiceBox, mark

CATEGORY_ROLE = Qt.ItemDataRole.UserRole
_NOTHING_ROLE = CATEGORY_ROLE + 1
TEXT_MARGIN = 12
_ENTER = (Qt.Key.Key_Return, Qt.Key.Key_Enter)


class _Completer(QCompleter):
    """Offers its rows as they are: which ones match the text was already decided."""

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.rows = QStandardItemModel(0, 1, self)
        self.setModel(self.rows)
        self.setCompletionMode(QCompleter.CompletionMode.UnfilteredPopupCompletion)
        self.setMaxVisibleItems(MAX_COMPLETIONS)
        # With the texts there, Enter would take a row that starts like what was typed
        # without having been chosen.
        self.setCompletionRole(_NOTHING_ROLE)
        popup = self.popup()
        popup.setObjectName(COMPLETIONS_NAME)
        popup.setAccessibleName("Descripciones que ya usaste")
        popup.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)  # They all fit.
        popup.setItemDelegate(_CompletionDelegate(popup))

    def pathFromIndex(self, index: QModelIndex) -> str:  # noqa: N802
        return index.data() or ""


class _CompletionDelegate(QStyledItemDelegate):
    """A description and, at the other end of the row, its usual category."""

    def paint(self, painter: QPainter, option: QStyleOptionViewItem, index: QModelIndex) -> None:
        option = QStyleOptionViewItem(option)
        self.initStyleOption(option, index)
        text, option.text = option.text, ""
        style = option.widget.style()
        style.drawControl(QStyle.ControlElement.CE_ItemViewItem, option, painter, option.widget)

        chosen = bool(option.state & QStyle.StateFlag.State_Selected)
        colors = option.palette
        area = option.rect.adjusted(TEXT_MARGIN, 0, -TEXT_MARGIN, 0)
        category = index.data(CATEGORY_ROLE) or ""
        # The description matters more, so the category never takes more than half of the row.
        category = option.fontMetrics.elidedText(
            category, Qt.TextElideMode.ElideRight, area.width() // 2
        )
        taken = option.fontMetrics.horizontalAdvance(category) + TEXT_MARGIN if category else 0
        middle = Qt.AlignmentFlag.AlignVCenter
        painter.save()
        painter.setFont(option.font)
        role = QPalette.ColorRole.HighlightedText if chosen else QPalette.ColorRole.Text
        painter.setPen(colors.color(role))
        painter.drawText(
            area,
            middle | Qt.AlignmentFlag.AlignLeft,
            option.fontMetrics.elidedText(text, Qt.TextElideMode.ElideRight, area.width() - taken),
        )
        if not chosen:
            painter.setPen(colors.color(QPalette.ColorRole.PlaceholderText))
        painter.drawText(area, middle | Qt.AlignmentFlag.AlignRight, category)
        painter.restore()


class DescriptionEdit(QLineEdit):
    """Text field that offers, while typing, the descriptions used before."""

    decided = Signal()
    """One was taken from the list, or Enter closed the list keeping what is written."""

    def __init__(self, habits: Habits, categories: Mapping[int, str], parent: QWidget) -> None:
        super().__init__(parent)
        self._habits = habits
        self._categories = categories
        self._completer = _Completer(self)
        self.popup = self._completer.popup()
        # Qt opens the list right after telling that the text changed.
        self.textEdited.connect(self._find)
        self._completer.activated[str].connect(self._take)
        self.setCompleter(self._completer)

    def _find(self, typed: str) -> None:
        rows = self._completer.rows
        rows.removeRows(0, rows.rowCount())
        for completion in self._habits.complete(typed):
            if completion.description != typed:
                row = QStandardItem(completion.description)
                row.setData(self._categories.get(completion.category_id), CATEGORY_ROLE)
                rows.appendRow(row)

    def _open(self) -> None:
        """Show the list on request; without a text, it has the most usual ones."""
        self._find(self.text())
        self._completer.setCompletionPrefix(self.text())
        self._completer.complete()
        self.popup.setCurrentIndex(QModelIndex())  # An empty text would match the first row.

    def _take(self, description: str) -> None:
        self.setText(description)
        self.decided.emit()

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802
        if self.popup.isVisible():
            if event.key() in _ENTER and not self.popup.currentIndex().isValid():
                self.popup.hide()
                self.decided.emit()
                return
        elif event.key() == Qt.Key.Key_Down:
            self._open()
            return
        super().keyPressEvent(event)


class ProposedField:
    """Keeps apart, in a field, what the application proposes from what the user decides."""

    def __init__(self, field: AmountEdit | ChoiceBox) -> None:
        self.field = field
        self.is_decided = False
        self._start = self._shown()
        changed = field.textEdited if isinstance(field, AmountEdit) else field.activated
        changed.connect(self._decide)

    def propose(self, value: Any) -> bool:
        """Fill in the field, unless the user has, and tell whether that changes its first value.

        None takes back what was proposed before.
        """
        if self.is_decided:
            return False
        self.field.set_value(self._start if value is None else value)
        is_new = value not in (None, self._start)
        mark(self.field, "proposed", is_new)
        return is_new

    def start_again(self) -> None:
        """Forget what was decided and return to the first value."""
        self.is_decided = False
        self.propose(None)

    def keep(self) -> None:
        """Make what it shows the value to return to."""
        self._start = self._shown()
        mark(self.field, "proposed", False)

    def _shown(self) -> Any:
        return None if self.field.is_empty else self.field.value()

    def _decide(self, _change: object) -> None:
        self.is_decided = not self.field.is_empty  # What is left empty can be proposed again.
        mark(self.field, "proposed", False)
