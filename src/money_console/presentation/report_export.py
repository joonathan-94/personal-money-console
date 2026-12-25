"""Turns a report into the text of a CSV, JSON or TXT file."""

from __future__ import annotations

import csv
import json
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from decimal import Decimal
from io import StringIO

from money_console import __version__
from money_console.application.dto import ReportDTO
from money_console.domain.money import Money
from money_console.presentation.formatting import (
    KAKEIBO_GROUP_LABELS,
    format_date,
    format_decimal,
    format_percent,
    format_period,
)

REPORT_SCHEMA_VERSION = 1


def _plain(value: Decimal) -> str:
    """Exact digits without the padding zeros the database adds."""
    text = f"{value:f}"
    return text.rstrip("0").rstrip(".") if "." in text else text


def _percent(value: Decimal) -> Decimal:
    return value.quantize(Decimal("0.01"))


def to_json(report: ReportDTO) -> str:
    """Complete export for other programs: exact numbers as text and ISO dates."""

    def money(value: Money) -> dict[str, str]:
        return {"amount": _plain(value.amount), "currency": value.unit.value}

    criteria = report.criteria
    content = {
        "type": "report",
        "schema_version": REPORT_SCHEMA_VERSION,
        "app_version": __version__,
        "generated_at": report.generated_at.isoformat(),
        "currency": report.currency.value,
        "filters": {
            "start_date": criteria.start_date.isoformat(),
            "end_date": criteria.end_date.isoformat(),
            "account": report.account_name,
            "kakeibo_group": criteria.kakeibo_group,
            "category": report.category_name,
        },
        "exchange_rates": [
            {
                "type": rate.rate_type.value,
                "value_clp": _plain(rate.value_clp),
                "effective_date": rate.effective_date.isoformat(),
                "fetched_at": rate.fetched_at.isoformat(),
                "source": rate.source,
                "is_manual": rate.is_manual,
            }
            for rate in report.rates
        ],
        "unconverted": [money(amount) for amount in report.unconverted],
        "totals": {
            "income": None if criteria.is_expense_only else money(report.income),
            "expense": money(report.expense),
            "net": None if criteria.is_expense_only else money(report.net),
        },
        "months": [
            {
                "period": str(month.period),
                "income": None if criteria.is_expense_only else money(month.income),
                "expense": money(month.expense),
            }
            for month in report.months
        ],
        "kakeibo_groups": [
            {
                "group": group.kakeibo_group.value,
                "expense": money(group.amount),
                "percent": _plain(_percent(group.percent)),
            }
            for group in report.groups
        ],
        "categories": [
            {
                "name": category.name,
                "group": category.kakeibo_group.value,
                "expense": money(category.amount),
                "percent": _plain(_percent(category.percent)),
            }
            for category in report.categories
        ],
        "goals": [
            {
                "name": goal.name,
                "target": money(goal.target),
                "saved": money(goal.saved),
                "percent": _plain(_percent(goal.percent)),
            }
            for goal in report.goals
        ],
    }
    return json.dumps(content, ensure_ascii=False, indent=2) + "\n"


def to_csv(report: ReportDTO) -> str:
    """One value per row, with the separators a spreadsheet expects in Chile."""
    buffer = StringIO()
    writer = csv.writer(buffer, delimiter=";")
    writer.writerow(("seccion", "nombre", "dato", "valor", "unidad"))
    for section, name, field, value, unit in _csv_rows(report):
        text = _plain(value).replace(".", ",") if isinstance(value, Decimal) else _safe(value)
        writer.writerow((section, _safe(name), field, text, unit))
    return buffer.getvalue()


def _safe(text: str) -> str:
    """Keep a spreadsheet from running a name typed by the user as a formula."""
    return f"'{text}" if text.startswith(("=", "+", "-", "@", "\t", "\r")) else text


def _csv_rows(report: ReportDTO) -> Iterator[tuple[str, str, str, str | Decimal, str]]:
    for name, value in _parameters(report):
        yield "parametro", name, "", value, ""
    for rate in report.rates:
        yield (
            "tasa",
            rate.rate_type.value,
            f"{rate.effective_date.isoformat()} {rate.source}",
            rate.value_clp,
            "CLP",
        )
    for amount in report.unconverted:
        yield "sin convertir", amount.unit.value, "", amount.amount, amount.unit.value
    with_income = not report.criteria.is_expense_only
    unit = report.currency.value
    for name, total in _totals(report):
        yield "total", name, "", total.amount, unit
    for month in report.months:
        if with_income:
            yield "mes", str(month.period), "Ingresos", month.income.amount, unit
        yield "mes", str(month.period), "Gastos", month.expense.amount, unit
    for group in report.groups:
        yield (
            "grupo",
            KAKEIBO_GROUP_LABELS[group.kakeibo_group],
            "Gastos",
            group.amount.amount,
            unit,
        )
    for category in report.categories:
        yield (
            "categoria",
            category.name,
            KAKEIBO_GROUP_LABELS[category.kakeibo_group],
            category.amount.amount,
            unit,
        )
    for goal in report.goals:
        yield "meta", goal.name, "Objetivo", goal.target.amount, goal.target.unit.value
        yield "meta", goal.name, "Ahorrado", goal.saved.amount, goal.saved.unit.value


def to_text(report: ReportDTO) -> str:
    """Readable summary with aligned columns."""
    lines = ["PERSONAL MONEY CONSOLE - REPORTE", ""]
    lines += _align([(f"{name}:", value) for name, value in _parameters(report)], right=False)

    def section(title: str, rows: list[tuple[str, ...]]) -> None:
        if rows:
            lines.extend(("", title.upper(), "-" * len(title), *_align(rows)))

    section("Totales", [(name, str(total)) for name, total in _totals(report)])
    if report.criteria.is_expense_only:
        section("Por mes", [(format_period(m.period), str(m.expense)) for m in report.months])
    else:
        header = ("Mes", "Ingresos", "Gastos", "Diferencia")
        rows = [
            (format_period(m.period), str(m.income), str(m.expense), str(m.net))
            for m in report.months
        ]
        section("Por mes", [header, *rows])
    section(
        "Gastos por grupo Kakeibo",
        [
            (KAKEIBO_GROUP_LABELS[g.kakeibo_group], str(g.amount), format_percent(g.percent))
            for g in report.groups
        ],
    )
    section(
        "Gastos por categoría",
        [(c.name, str(c.amount), format_percent(c.percent)) for c in report.categories],
    )
    section(
        "Metas de ahorro",
        [(g.name, f"{g.saved} de {g.target}", format_percent(g.percent)) for g in report.goals],
    )
    section(
        "Tasas usadas",
        [
            (
                f"{r.rate_type.value} al {format_date(r.effective_date)} ({r.source})",
                f"${format_decimal(r.value_clp, 2)}",
            )
            for r in report.rates
        ],
    )
    section(
        "Montos sin convertir por falta de tasa",
        [(amount.unit.value, str(amount)) for amount in report.unconverted],
    )
    return "\n".join(lines) + "\n"


def _parameters(report: ReportDTO) -> list[tuple[str, str]]:
    group = report.criteria.kakeibo_group
    return [
        ("Desde", format_date(report.criteria.start_date)),
        ("Hasta", format_date(report.criteria.end_date)),
        ("Cuenta", report.account_name or "Todas"),
        ("Grupo Kakeibo", KAKEIBO_GROUP_LABELS[group] if group else "Todos"),
        ("Categoría", report.category_name or "Todas"),
        ("Moneda", report.currency.value),
        ("Generado", f"{report.generated_at.astimezone():%d-%m-%Y %H:%M}"),
        ("Versión de la aplicación", __version__),
    ]


def _totals(report: ReportDTO) -> list[tuple[str, Money]]:
    if report.criteria.is_expense_only:
        return [("Gastos", report.expense)]
    return [
        ("Ingresos", report.income),
        ("Gastos", report.expense),
        ("Diferencia", report.net),
    ]


def _align(rows: list[tuple[str, ...]], *, right: bool = True) -> list[str]:
    widths = [max(len(row[column]) for row in rows) for column in range(len(rows[0]))]
    return [
        "  ".join(
            cell.rjust(width) if right and column else cell.ljust(width)
            for column, (cell, width) in enumerate(zip(row, widths, strict=True))
        ).rstrip()
        for row in rows
    ]


@dataclass(frozen=True, slots=True)
class ExportFormat:
    label: str
    suffix: str
    render: Callable[[ReportDTO], str]
    encoding: str = "utf-8"


# Excel only recognizes UTF-8 in CSV files that start with a byte order mark.
EXPORT_FORMATS = (
    ExportFormat("Planilla CSV", ".csv", to_csv, "utf-8-sig"),
    ExportFormat("Datos JSON", ".json", to_json),
    ExportFormat("Texto legible", ".txt", to_text),
)
