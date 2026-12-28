"""Charts painted with Qt in the size, font and colors of the widget that shows them."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from decimal import Decimal
from math import ceil, floor, log10

from PySide6.QtCore import QEasingCurve, QEvent, QPoint, QPointF, QRectF, Qt, QVariantAnimation
from PySide6.QtGui import QColor, QMouseEvent, QPainter, QPainterPath, QPaintEvent, QPen
from PySide6.QtWidgets import QSizePolicy, QToolTip, QWidget

from money_console.application.dto import GoalTotalDTO, GroupTotalDTO, MonthTotalDTO
from money_console.presentation.formatting import (
    KAKEIBO_GROUP_LABELS,
    MONTH_NAMES,
    format_compact,
    format_percent,
    format_period,
)
from money_console.presentation.motion import motion
from money_console.presentation.palettes import ChartColors
from money_console.presentation.theme import shown_look

MAX_BAR_PX = 24
BAR_RADIUS = 3
BAR_GAP = 2
MAX_COLUMN_MONTHS = 18
MAX_GOALS = 8
MAX_INTERVALS = 5
MARGIN = 8
GROW_MS = 600
LINE_WIDTH = 2

# Paints and returns the area of each month, group or goal, in the order of the tips.
Draw = Callable[[QPainter, ChartColors, QRectF], list[QRectF]]


@dataclass(frozen=True, slots=True)
class Chart:
    """What to draw, the text that replaces it for screen readers and the exact figures."""

    description: str
    draw: Draw
    tips: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class _Series:
    name: str
    color: str
    values: Sequence[float]


def axis_ticks(highest: float) -> list[float]:
    """Return round values from zero, at most `MAX_INTERVALS` steps, up to `highest`."""
    rough = highest / MAX_INTERVALS
    magnitude = 10 ** floor(log10(rough))
    step = next(m * magnitude for m in (1, 2, 5, 10) if m * magnitude >= rough * (1 - 1e-9))
    return [step * index for index in range(floor(highest / step + 1e-9) + 1)]


def evolution_chart(months: Sequence[MonthTotalDTO], *, expense_only: bool = False) -> Chart | None:
    if all(month.income.is_zero and month.expense.is_zero for month in months):
        return None
    expense = [float(month.expense.amount) for month in months]
    income = [float(month.income.amount) for month in months]
    if expense_only and not any(expense):
        return None
    with_year = months[0].period.year != months[-1].period.year
    labels = [
        MONTH_NAMES[m.period.month - 1][:3] + (f"\n{m.period.year}" if with_year else "")
        for m in months
    ]

    def draw(painter: QPainter, theme: ChartColors, area: QRectF) -> list[QRectF]:
        series = [_Series("Gastos", theme.expense, expense)]
        if not expense_only:
            series.insert(0, _Series("Ingresos", theme.income, income))
        return _draw_evolution(painter, theme, area, series, labels)

    def tip(month: MonthTotalDTO) -> str:
        title = format_period(month.period).capitalize()
        if expense_only:
            return f"{title}\nGastos: {month.expense}"
        return (
            f"{title}\nIngresos: {month.income}\nGastos: {month.expense}\nDiferencia: {month.net}"
        )

    last = months[-1]
    return Chart(
        f"Evolución mensual hasta {format_period(last.period)}: "
        + ("" if expense_only else f"ingresos {last.income}, ")
        + f"gastos {last.expense}.",
        draw,
        tuple(map(tip, months)),
    )


def group_chart(groups: Sequence[GroupTotalDTO]) -> Chart | None:
    if all(group.amount.is_zero for group in groups):
        return None
    names = [KAKEIBO_GROUP_LABELS[group.kakeibo_group] for group in groups]
    percents = [group.percent for group in groups]

    def draw(painter: QPainter, theme: ChartColors, area: QRectF) -> list[QRectF]:
        return _draw_percent_bars(painter, theme, area, names, percents, theme.expense, track=False)

    tips = tuple(
        f"{name}\n{group.amount} · {format_percent(group.percent)} del gasto"
        for name, group in zip(names, groups, strict=True)
    )
    return Chart(f"Gastos por grupo: {_describe(names, percents)}.", draw, tips)


def goals_chart(goals: Sequence[GoalTotalDTO]) -> Chart | None:
    if not goals:
        return None
    shown = goals[:MAX_GOALS]
    names = [goal.name for goal in shown]
    percents = [goal.percent for goal in shown]

    def draw(painter: QPainter, theme: ChartColors, area: QRectF) -> list[QRectF]:
        return _draw_percent_bars(painter, theme, area, names, percents, theme.goal, track=True)

    tips = tuple(
        f"{goal.name}\n{goal.saved} de {goal.target} · {format_percent(goal.percent)}"
        for goal in shown
    )
    return Chart(f"Avance de metas: {_describe(names, percents)}.", draw, tips)


def _describe(names: Sequence[str], percents: Sequence[Decimal]) -> str:
    return ", ".join(
        f"{name} {format_percent(percent)}" for name, percent in zip(names, percents, strict=True)
    )


def _draw_evolution(
    painter: QPainter,
    theme: ChartColors,
    area: QRectF,
    series: Sequence[_Series],
    labels: Sequence[str],
) -> list[QRectF]:
    metrics = painter.fontMetrics()
    line_height = metrics.height()
    highest = max(value for item in series for value in item.values) * 1.05
    ticks = axis_ticks(highest)
    tick_width = max(metrics.horizontalAdvance(format_compact(tick)) for tick in ticks)
    label_lines = 1 + max(label.count("\n") for label in labels)
    plot = area.adjusted(
        tick_width + MARGIN, line_height * 1.6, 0, -label_lines * line_height - MARGIN / 2
    )
    if plot.width() <= 0 or plot.height() <= 0:
        return []

    def y_of(value: float) -> float:
        return plot.bottom() - value / highest * plot.height()

    _draw_legend(painter, theme, QPointF(plot.left(), area.top()), series)
    for tick in ticks:
        y = round(y_of(tick)) + 0.5
        painter.setPen(QPen(QColor(theme.grid), 1))
        painter.drawLine(QPointF(plot.left(), y), QPointF(plot.right(), y))
        painter.setPen(QColor(theme.muted))
        painter.drawText(
            QRectF(area.left(), y - line_height / 2, tick_width, line_height),
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
            format_compact(tick),
        )

    slot = plot.width() / len(labels)
    centers = [plot.left() + slot * (index + 0.5) for index in range(len(labels))]
    widest = max(metrics.horizontalAdvance(line) for label in labels for line in label.split("\n"))
    # Skip labels rather than let them run into each other.
    every = max(1, ceil((widest + MARGIN) / slot))
    for center, label in list(zip(centers, labels, strict=True))[::every]:
        painter.drawText(
            QRectF(center - widest, plot.bottom() + MARGIN / 2, widest * 2, area.height()),
            Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop,
            label,
        )

    if len(labels) <= MAX_COLUMN_MONTHS:
        width = min(MAX_BAR_PX, slot * 0.72 / len(series))
        group_width = width * len(series) + BAR_GAP * (len(series) - 1)
        for index, item in enumerate(series):
            offset = index * (width + BAR_GAP) - group_width / 2
            for center, value in zip(centers, item.values, strict=True):
                top = y_of(value)
                bar = QRectF(center + offset, top, width, plot.bottom() - top)
                _fill_bar(painter, bar, item.color, vertical=True)
    else:
        for item in series:
            path = QPainterPath()
            for index, (center, value) in enumerate(zip(centers, item.values, strict=True)):
                point = QPointF(center, y_of(value))
                path.lineTo(point) if index else path.moveTo(point)
            pen = QPen(QColor(item.color), LINE_WIDTH)
            pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
            painter.strokePath(path, pen)
    return [
        QRectF(plot.left() + slot * i, plot.top(), slot, plot.height()) for i in range(len(labels))
    ]


def _draw_legend(
    painter: QPainter, theme: ChartColors, start: QPointF, series: Sequence[_Series]
) -> None:
    metrics = painter.fontMetrics()
    swatch = metrics.ascent() * 0.8
    x = start.x()
    for item in series:
        box = QRectF(x, start.y() + (metrics.height() - swatch) / 2, swatch, swatch)
        painter.fillRect(box, QColor(item.color))
        painter.setPen(QColor(theme.ink))
        x += swatch + MARGIN
        painter.drawText(QPointF(x, start.y() + metrics.ascent()), item.name)
        x += metrics.horizontalAdvance(item.name) + MARGIN * 2


def _draw_percent_bars(
    painter: QPainter,
    theme: ChartColors,
    area: QRectF,
    names: Sequence[str],
    percents: Sequence[Decimal],
    color: str,
    *,
    track: bool,
) -> list[QRectF]:
    """Horizontal bars, the first on top. With `track`, the scale ends at 100 %."""
    metrics = painter.fontMetrics()
    values = [min(float(percent), 100.0) if track else float(percent) for percent in percents]
    limit = 100.0 if track else max(values)
    texts = [format_percent(percent) for percent in percents]
    name_width = min(max(map(metrics.horizontalAdvance, names)), area.width() * 0.35)
    left = area.left() + name_width + MARGIN
    room = area.right() - left - max(map(metrics.horizontalAdvance, texts)) - MARGIN
    if room <= 0:
        return []
    slot = area.height() / len(names)
    height = min(MAX_BAR_PX, slot * 0.6)
    for index, (name, value, text) in enumerate(zip(names, values, texts, strict=True)):
        row = QRectF(area.left(), area.top() + slot * index, area.width(), slot)
        top = row.center().y() - height / 2
        painter.setPen(QColor(theme.ink))
        painter.drawText(
            QRectF(area.left(), row.top(), name_width, slot),
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
            metrics.elidedText(name, Qt.TextElideMode.ElideRight, int(name_width) + 1),
        )
        if track:
            background = QColor(color)
            background.setAlphaF(0.18)
            _fill_bar(painter, QRectF(left, top, room, height), background, vertical=False)
        width = value / limit * room
        _fill_bar(painter, QRectF(left, top, width, height), color, vertical=False)
        painter.setPen(QColor(theme.ink))
        painter.drawText(
            QRectF(left + (room if track else width) + MARGIN, row.top(), area.width(), slot),
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            text,
        )
    return [
        QRectF(area.left(), area.top() + slot * i, area.width(), slot) for i in range(len(names))
    ]


def _fill_bar(painter: QPainter, bar: QRectF, color: str | QColor, *, vertical: bool) -> None:
    """Round only the end that shows the value; the other one rests on the axis."""
    if bar.width() <= 0 or bar.height() <= 0:
        return
    painter.save()
    painter.setClipRect(bar, Qt.ClipOperation.IntersectClip)
    rounded = bar.adjusted(0, 0, 0, BAR_RADIUS) if vertical else bar.adjusted(-BAR_RADIUS, 0, 0, 0)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor(color))
    painter.drawRoundedRect(rounded, BAR_RADIUS, BAR_RADIUS)
    painter.restore()


class ChartView(QWidget):
    """Shows a chart, with its exact figures under the mouse, or a text while it is empty."""

    def __init__(self, empty_text: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._empty_text = empty_text
        self._chart: Chart | None = None
        self.zones: list[QRectF] = []
        self.hovered = -1
        self.setMouseTracking(True)
        self._grown = 1.0  # Part of the chart already uncovered.
        self._growth = QVariantAnimation(self)
        self._growth.setStartValue(0.0)
        self._growth.setEndValue(1.0)
        self._growth.setDuration(GROW_MS)
        self._growth.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._growth.valueChanged.connect(self._grow)
        self.setMinimumSize(200, 140)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.set_chart(None)

    @property
    def chart(self) -> Chart | None:
        return self._chart

    def set_chart(self, chart: Chart | None) -> None:
        previous = self._chart.description if self._chart else None
        self._chart = chart
        self.zones, self.hovered = [], -1
        # Grow only with different data: reloading the same page must not flicker.
        if chart and chart.description != previous and motion().enabled and self.isVisible():
            self._grown = 0.0
            self._growth.start()
        self.setAccessibleName(chart.description if chart else self._empty_text)
        self.update()

    def _grow(self, value: float) -> None:
        self._grown = value
        self.update()

    def mouseMoveEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        place = event.position()
        found = (index for index, zone in enumerate(self.zones) if zone.contains(place))
        self._hover(next(found, -1), event.globalPosition().toPoint())

    def leaveEvent(self, _event: QEvent) -> None:  # noqa: N802
        self._hover(-1, QPoint())

    def _hover(self, index: int, place: QPoint) -> None:
        if index == self.hovered:
            return
        self.hovered = index
        # At once: these figures are part of the chart, not help about it.
        QToolTip.showText(place, self._chart.tips[index] if index >= 0 else "", self)
        self.update()

    def paintEvent(self, _event: QPaintEvent) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        area = QRectF(self.rect()).adjusted(MARGIN, MARGIN, -MARGIN, -MARGIN)
        if self._chart is not None:
            # Bars rise from the axis: uncover the drawing from the bottom up.
            top = area.bottom() - area.height() * self._grown
            if self._grown < 1.0:
                painter.setClipRect(QRectF(0, top, self.width(), self.height() - top))
            if 0 <= self.hovered < len(self.zones):
                wash = QColor(shown_look().chart.muted)
                wash.setAlphaF(0.14)
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(wash)
                painter.drawRoundedRect(self.zones[self.hovered], BAR_RADIUS, BAR_RADIUS)
            self.zones = self._chart.draw(painter, shown_look().chart, area)
        else:
            painter.drawText(
                area, Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap, self._empty_text
            )
