"""Charts drawn with Matplotlib outside the UI thread and shown as images."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from decimal import Decimal
from io import BytesIO
from threading import Lock
from typing import TYPE_CHECKING

from PySide6.QtCore import QEvent, QSize, Qt, QTimer
from PySide6.QtGui import QPalette, QPixmap, QResizeEvent
from PySide6.QtWidgets import QLabel, QSizePolicy, QWidget

from money_console.application.dto import GoalTotalDTO, GroupTotalDTO, MonthTotalDTO
from money_console.presentation.errors import error_message
from money_console.presentation.formatting import (
    KAKEIBO_GROUP_LABELS,
    MONTH_NAMES,
    format_compact,
    format_percent,
    format_period,
)
from money_console.presentation.task_runner import TaskRunner

if TYPE_CHECKING:
    from matplotlib.axes import Axes

RESIZE_DELAY_MS = 150
BASE_DPI = 100
MAX_BAR_PX = 24
MAX_COLUMN_MONTHS = 18
MAX_GOALS = 8

# Matplotlib keeps global state (style and font caches), so only one chart is drawn at a time.
_MATPLOTLIB_LOCK = Lock()


@dataclass(frozen=True, slots=True)
class ChartTheme:
    """Colors checked for contrast and color blindness on the surfaces of the app."""

    ink: str
    muted: str
    grid: str
    income: str
    expense: str
    goal: str

    @classmethod
    def from_palette(cls, palette: QPalette) -> ChartTheme:
        surface = palette.color(QPalette.ColorRole.Window)
        if surface.lightness() < 128:
            return cls("#efefef", "#a8a8a8", "#404040", "#338ced", "#e76624", "#00a888")
        return cls("#191919", "#666666", "#dcdcdc", "#257de0", "#f47230", "#00b894")


@dataclass(frozen=True, slots=True)
class Chart:
    """What to draw plus the text that replaces it for screen readers."""

    description: str
    draw: Callable[[Axes, ChartTheme, QSize], None]


def evolution_chart(months: Sequence[MonthTotalDTO], *, expense_only: bool = False) -> Chart | None:
    if all(month.income.is_zero and month.expense.is_zero for month in months):
        return None
    with_year = months[0].period.year != months[-1].period.year
    labels = [
        MONTH_NAMES[m.period.month - 1][:3] + (f"\n{m.period.year}" if with_year else "")
        for m in months
    ]
    expense = [float(month.expense.amount) for month in months]
    income = [] if expense_only else [float(month.income.amount) for month in months]
    positions = range(len(months))

    def series(theme: ChartTheme, offset: float) -> list[tuple[list[float], float, str, str]]:
        shown = [(expense, offset, theme.expense, "Gastos")]
        return [(income, -offset, theme.income, "Ingresos"), *shown] if income else shown

    def draw(axes: Axes, theme: ChartTheme, size: QSize) -> None:
        if len(months) <= MAX_COLUMN_MONTHS:
            slot_px = size.width() * 0.85 / len(months)
            width = min(0.36, MAX_BAR_PX / slot_px)
            # Leaves 2 px between both columns; a single one goes centered.
            offset = width / 2 + 1 / slot_px if income else 0
            for values, side, color, name in series(theme, offset):
                axes.bar([p + side for p in positions], values, width, color=color, label=name)
            axes.set_xlim(-0.6, len(months) - 0.4)
        else:
            for values, _side, color, name in series(theme, 0):
                axes.plot(positions, values, color=color, linewidth=1.5, label=name)
        step = max(1, -(-len(months) * 44 // max(size.width(), 1)))
        axes.set_xticks(list(positions)[::step], labels[::step])
        axes.yaxis.set_major_formatter(lambda value, _position: format_compact(value))
        axes.yaxis.grid(True, color=theme.grid, linewidth=0.7)
        axes.set_ylim(bottom=0)
        axes.locator_params(axis="y", nbins=5)
        axes.legend(
            loc="lower left",
            bbox_to_anchor=(0, 1),
            ncols=2,
            frameon=False,
            labelcolor=theme.ink,
            borderaxespad=0.2,
            handlelength=0.9,
            handleheight=0.9,
        )

    last = months[-1]
    return Chart(
        f"Evolución mensual hasta {format_period(last.period)}: "
        + ("" if expense_only else f"ingresos {last.income}, ")
        + f"gastos {last.expense}.",
        draw,
    )


def group_chart(groups: Sequence[GroupTotalDTO]) -> Chart | None:
    if all(group.amount.is_zero for group in groups):
        return None
    names = [KAKEIBO_GROUP_LABELS[group.kakeibo_group] for group in groups]
    percents = [group.percent for group in groups]

    def draw(axes: Axes, theme: ChartTheme, size: QSize) -> None:
        _draw_percent_bars(axes, theme, size, names, percents, theme.expense, track=False)

    return Chart(f"Gastos por grupo: {_describe(names, percents)}.", draw)


def goals_chart(goals: Sequence[GoalTotalDTO]) -> Chart | None:
    if not goals:
        return None
    shown = goals[:MAX_GOALS]
    names = [goal.name if len(goal.name) <= 24 else f"{goal.name[:23]}…" for goal in shown]
    percents = [goal.percent for goal in shown]

    def draw(axes: Axes, theme: ChartTheme, size: QSize) -> None:
        _draw_percent_bars(axes, theme, size, names, percents, theme.goal, track=True)

    return Chart(f"Avance de metas: {_describe(names, percents)}.", draw)


def _describe(names: Sequence[str], percents: Sequence[Decimal]) -> str:
    return ", ".join(
        f"{name} {format_percent(percent)}" for name, percent in zip(names, percents, strict=True)
    )


def _draw_percent_bars(
    axes: Axes,
    theme: ChartTheme,
    size: QSize,
    names: Sequence[str],
    percents: Sequence[Decimal],
    color: str,
    *,
    track: bool,
) -> None:
    """Horizontal bars, the first on top. With `track`, the scale ends at 100 %."""
    positions = range(len(names))
    height = min(0.6, MAX_BAR_PX / (size.height() * 0.9 / len(names)))
    values = [min(float(percent), 100.0) if track else float(percent) for percent in percents]
    if track:
        axes.barh(positions, [100] * len(names), height, color=color, alpha=0.18)
    axes.barh(positions, values, height, color=color)
    limit = 100.0 if track else max(values)
    for position, value, percent in zip(positions, values, percents, strict=True):
        axes.annotate(
            format_percent(percent),
            (limit if track else value, position),
            xytext=(6, 0),
            textcoords="offset points",
            va="center",
            color=theme.ink,
            annotation_clip=False,
        )
    axes.set_xlim(0, limit * 1.18)
    axes.set_ylim(len(names) - 0.4, -0.6)
    axes.set_yticks(list(positions), list(names))
    axes.tick_params(axis="y", labelcolor=theme.ink)
    axes.xaxis.set_visible(False)


def render_png(chart: Chart, theme: ChartTheme, size: QSize, scale: float) -> bytes:
    """Draw the chart at the exact pixel size of its widget."""
    with _MATPLOTLIB_LOCK:
        # Imported here because it takes long and must not delay the start of the app.
        from matplotlib import rc_context
        from matplotlib.backends.backend_agg import FigureCanvasAgg
        from matplotlib.figure import Figure

        with rc_context({"font.family": ["Segoe UI", "DejaVu Sans"], "font.size": 9}):
            figure = Figure(
                figsize=(size.width() / BASE_DPI, size.height() / BASE_DPI),
                dpi=BASE_DPI * scale,
                facecolor="none",  # Shows the surface of whatever contains the chart.
                layout="constrained",
            )
            FigureCanvasAgg(figure)
            axes = figure.add_subplot(facecolor="none")
            axes.set_axisbelow(True)
            axes.spines[:].set_visible(False)
            axes.tick_params(length=0, labelcolor=theme.muted)
            chart.draw(axes, theme, size)
            buffer = BytesIO()
            figure.savefig(buffer, format="png")
            return buffer.getvalue()


class ChartView(QLabel):
    """Shows a chart and draws it again when its size or the theme change."""

    def __init__(self, runner: TaskRunner, empty_text: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._runner = runner
        self._empty_text = empty_text
        self._chart: Chart | None = None
        self._last_request = 0
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setWordWrap(True)
        self.setMinimumSize(200, 140)
        # The image must adapt to the layout, never the other way around.
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Ignored)
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(RESIZE_DELAY_MS)
        self._timer.timeout.connect(self._render)

    def set_chart(self, chart: Chart | None) -> None:
        self._chart = chart
        self._last_request += 1
        self.setAccessibleName(chart.description if chart else self._empty_text)
        self.setToolTip(chart.description if chart else "")
        if chart is None:
            self._timer.stop()
            self.setText(self._empty_text)
        else:
            self._timer.start()

    def resizeEvent(self, event: QResizeEvent) -> None:  # noqa: N802
        super().resizeEvent(event)
        if self._chart is not None:
            self._timer.start()

    def changeEvent(self, event: QEvent) -> None:  # noqa: N802
        super().changeEvent(event)
        if event.type() == QEvent.Type.PaletteChange and self._chart is not None:
            self._timer.start()

    def _render(self) -> None:
        chart = self._chart
        # Hidden charts wait for the resize event they get when their tab is shown.
        if chart is None or not self.isVisible():
            return
        self._last_request += 1
        request = self._last_request
        theme, size = ChartTheme.from_palette(self.palette()), self.size()
        scale = self.devicePixelRatioF()

        def show(image: bytes) -> None:
            if request == self._last_request:
                pixmap = QPixmap()
                pixmap.loadFromData(image, "PNG")
                pixmap.setDevicePixelRatio(scale)
                self.setPixmap(pixmap)

        self._runner.run(
            lambda: render_png(chart, theme, size, scale),
            show,
            lambda exc: self.setText(error_message(exc)),
            owner=self,
        )
