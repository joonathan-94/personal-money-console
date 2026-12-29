from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from html import escape
from typing import Any

from PySide6.QtCore import QSize
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from money_console.application import ReviewInput, ReviewService
from money_console.application.dto import PeriodSummaryDTO, ReviewDTO, ReviewPeriodDTO
from money_console.bootstrap import AppContext
from money_console.domain.enums import CurrencyUnit
from money_console.domain.kakeibo_review import REVIEW_FIELDS
from money_console.domain.money import Money
from money_console.domain.period import Period
from money_console.presentation.formatting import (
    KAKEIBO_GROUP_LABELS,
    format_date,
    format_period,
    missing_rates_notice,
)
from money_console.presentation.pages import MonthlyPage
from money_console.presentation.task_runner import TaskRunner
from money_console.presentation.widgets import (
    Column,
    DateEdit,
    FormDialog,
    Note,
    PrimaryButton,
    RecordTable,
    confirm,
)

ANSWER_HEIGHT = 72
MIN_ANSWER_HEIGHT = 48

QUESTIONS = {
    "summary": "¿Cómo fue el mes?",
    "what_worked": "¿Qué funcionó?",
    "what_to_improve": "¿Qué quieres mejorar?",
    "savings_reflection": "¿Cómo te fue con el ahorro?",
}


@dataclass(frozen=True, slots=True)
class ComparisonRow:
    id: int
    label: str
    current: str
    previous: str
    difference: str


def compare(view: ReviewPeriodDTO) -> list[ComparisonRow]:
    now, before = view.current, view.previous
    amounts = [
        ("Ingresos", now.income, before.income),
        ("Gastos", now.expense, before.expense),
        *(
            (f"   {label}", now.expense_by_group[group], before.expense_by_group[group])
            for group, label in KAKEIBO_GROUP_LABELS.items()
        ),
        ("Ingresos menos gastos", now.net, before.net),
        ("Aportado a metas", now.goal_savings, before.goal_savings),
    ]
    rows = [
        (label, str(current), str(previous), _signed(current - previous))
        for label, current, previous in amounts
    ]
    rows.append(("Presupuestos superados", _exceeded(now), _exceeded(before), ""))
    return [ComparisonRow(number, *row) for number, row in enumerate(rows)]


def remember_plan(view: ReviewPeriodDTO) -> str:
    """Put what was planned next to what happened, or say nothing without a plan."""
    if view.planned_savings is None:
        return ""
    return f"Tu plan era ahorrar {view.planned_savings}. Ingresos menos gastos: {view.current.net}."


def _signed(amount: Money) -> str:
    return f"+{amount}" if amount.is_positive else str(amount)


def _exceeded(summary: PeriodSummaryDTO) -> str:
    if not summary.budget_count:
        return "—"
    return f"{summary.exceeded_budgets} de {summary.budget_count}"


class _AnswerEdit(QPlainTextEdit):
    """A few lines; the size Qt suggests makes the form taller than many screens."""

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(super().sizeHint().width(), ANSWER_HEIGHT)

    def minimumSizeHint(self) -> QSize:  # noqa: N802
        return QSize(super().minimumSizeHint().width(), MIN_ANSWER_HEIGHT)


class ReviewDialog(FormDialog):
    help_topic = "revision"

    def __init__(
        self, service: ReviewService, runner: TaskRunner, parent: QWidget, view: ReviewPeriodDTO
    ) -> None:
        super().__init__(f"Revisión de {format_period(view.period)}", runner, parent)
        self._service = service
        self._period = view.period
        self.resize(560, 620)
        now = view.current
        figures = QLabel(
            f"Ingresos {now.income} · Gastos {now.expense} · Diferencia {now.net}", self
        )
        self.form.setRowWrapPolicy(self.form.RowWrapPolicy.WrapAllRows)
        self.form.addRow(figures)
        if view.planned_savings is not None:
            self.form.addRow(Note(f"Tu plan era ahorrar {view.planned_savings}.", self))
        self.answers: dict[str, QPlainTextEdit] = {}
        for name in REVIEW_FIELDS:
            edit = _AnswerEdit(getattr(view.review, name) if view.review else "", self)
            edit.setTabChangesFocus(True)
            self.answers[name] = edit
            self.form.addRow(QUESTIONS[name], edit)
        self.date_edit = DateEdit(view.review.reviewed_on if view.review else None, self)
        self.form.addRow("Fecha de la revisión:", self.date_edit)

    def reject(self) -> None:
        """Ask before losing written answers, for example after pressing Esc."""
        is_modified = any(edit.document().isModified() for edit in self.answers.values())
        if is_modified and not confirm(
            self,
            "Descartar cambios",
            "¿Cerrar sin guardar lo que escribiste?",
            "Descartar",
            danger=True,
        ):
            return
        super().reject()

    def build_operation(self) -> Callable[[], Any]:
        data = ReviewInput(
            reviewed_on=self.date_edit.value(),
            **{name: edit.toPlainText() for name, edit in self.answers.items()},
        )
        return lambda: self._service.save(self._period, data)


class ReviewPage(MonthlyPage):
    title = "Revisión Kakeibo"
    help_topic = "revision"
    history_types = ("MonthlyPlan", "KakeiboReview")

    def __init__(self, context: AppContext, runner: TaskRunner, parent: QWidget) -> None:
        super().__init__(context, runner, parent)
        self._view: ReviewPeriodDTO | None = None

        toolbar = QHBoxLayout()
        self.write_button = PrimaryButton("Escribir revisión", self)
        self.delete_button = QPushButton("Eliminar", self)
        toolbar.addWidget(self.write_button)
        toolbar.addWidget(self.delete_button)
        toolbar.addStretch()
        self.page_layout.addLayout(toolbar)

        self.table: RecordTable[ComparisonRow] = RecordTable(
            (
                Column("Comparación", lambda r: r.label),
                Column("Este mes", lambda r: r.current, numeric=True),
                Column("Mes anterior", lambda r: r.previous, numeric=True),
                Column("Cambio", lambda r: r.difference, numeric=True),
            ),
            stretch=0,
            parent=self,
        )
        self.notice_label = QLabel(self)
        self.notice_label.setWordWrap(True)
        self.notice_label.hide()
        self.review_text = QTextBrowser(self)
        self.review_text.setOpenLinks(False)
        self.history_table: RecordTable[ReviewDTO] = RecordTable(
            (
                Column("Mes revisado", lambda r: format_period(r.period)),
                Column("Fecha", lambda r: format_date(r.reviewed_on)),
            ),
            stretch=0,
            empty_text="Aquí quedarán las revisiones que escribas.",
            parent=self,
        )

        figures = QVBoxLayout()
        figures.addWidget(self.table)
        figures.addWidget(self.notice_label)
        figures.addWidget(QLabel("Revisiones guardadas (doble clic para abrir)", self))
        figures.addWidget(self.history_table, 1)
        columns = QHBoxLayout()
        columns.setSpacing(16)
        columns.addLayout(figures, 1)
        columns.addWidget(self.review_text, 1)
        self.page_layout.addLayout(columns, 1)

        self.write_button.clicked.connect(self._write)
        self.delete_button.clicked.connect(self._delete)
        self.history_table.doubleClicked.connect(self._open_selected)
        self._show_review()

    def show_period(self, period: Period) -> None:
        self._view = None
        self._show_review()
        super().show_period(period)

    def reload(self) -> None:
        service, period = self.services.reviews, self.period
        currency = CurrencyUnit(self._context.settings.general.base_currency)
        self.load(
            lambda: (service.get_period(period, currency), service.list_all()),
            lambda result: self._show_view(*result),
        )

    def _show_view(self, view: ReviewPeriodDTO, history: tuple[ReviewDTO, ...]) -> None:
        self._view = view
        self.table.set_records(compare(view))
        self.table.fit_height()
        self.history_table.set_records(history)
        units = view.current.missing_rates | view.previous.missing_rates
        self.notice_label.setText(missing_rates_notice(units))
        self.notice_label.setVisible(bool(units))
        self._show_review()

    def _show_review(self) -> None:
        view = self._view
        review = view.review if view else None
        self.write_button.setText("Editar revisión" if review else "Escribir revisión")
        self.write_button.setEnabled(view is not None and view.period <= Period.current())
        self.delete_button.setEnabled(review is not None)
        if view is None:
            self.review_text.clear()
        elif review is None:
            plan = remember_plan(view)
            self.review_text.setPlainText(
                f"{plan}\n\n" * bool(plan) + "Este mes aún no tiene una revisión.\n\n"
                "Mira las cifras, compáralas con el mes anterior y escribe qué aprendiste."
            )
        else:
            # The answers are plain text typed by the user, never markup.
            sections = [f"<p><i>Revisado el {format_date(review.reviewed_on)}</i></p>"]
            if plan := remember_plan(view):
                sections.append(f"<p>{plan}</p>")
            for name, question in QUESTIONS.items():
                answer = escape(getattr(review, name)).replace("\n", "<br>") or "—"
                sections.append(f"<h3>{question}</h3><p>{answer}</p>")
            self.review_text.setHtml("".join(sections))

    def _write(self) -> None:
        if self._view is not None:
            dialog = ReviewDialog(self.services.reviews, self._runner, self, self._view)
            self.open_form(dialog, "Revisión guardada")

    def _delete(self) -> None:
        service, period = self.services.reviews, self.period
        if confirm(
            self,
            "Eliminar",
            f"¿Eliminar la revisión de {format_period(period)}?\n\n"
            "Lo que escribiste no se podrá recuperar. Tus movimientos no cambiarán.",
            "Eliminar",
            danger=True,
        ):
            self.run(lambda: service.delete(period), self._finish_delete)

    def _finish_delete(self, _result: object) -> None:
        self.notified.emit("Revisión eliminada")
        self.reload()

    def _open_selected(self) -> None:
        review = self.history_table.selected()
        if review is not None:
            self.show_period(review.period)
