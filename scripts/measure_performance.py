"""Time what the application reads and count its queries. It never writes, so it works
on any database.

python scripts/measure_performance.py --database-url URL
python scripts/measure_performance.py --database-url URL --files

The second one times the backup and the CSV files instead of the screens.
"""

from __future__ import annotations

import argparse
import statistics
import time
from collections import deque
from collections.abc import Callable, Iterable
from decimal import Decimal

from sqlalchemy import event

from money_console.application import AppServices
from money_console.application.csv_service import CsvKind
from money_console.application.ports import ActivityFilter, MovementFilter, ReportFilter
from money_console.config.settings import load_settings, require_database_url
from money_console.domain.enums import CurrencyUnit, KakeiboGroup, MovementKind
from money_console.domain.period import Period
from money_console.infrastructure.database import create_engine_from_url, create_session_factory
from money_console.infrastructure.unit_of_work import SqlAlchemyUnitOfWork

REPETITIONS = 5
SLOW_REPETITIONS = 2  # For what takes more than a second.


def screen_cases(services: AppServices, total: int) -> dict[str, Callable[[], object]]:
    current = Period.current()
    usd = CurrencyUnit.USD

    def open_report(
        months: int, currency: CurrencyUnit = CurrencyUnit.CLP, group: KakeiboGroup | None = None
    ) -> None:
        services.movements.get_catalog()
        services.reports.generate(
            ReportFilter(current.shift(1 - months).start, current.end, kakeibo_group=group),
            currency,
        )

    def open_history(text: str) -> None:
        criteria = ActivityFilter(("Movement", "Transfer"), search_text=text)
        services.activity.list_page(criteria)
        services.activity.count_by_action(criteria)

    return {
        "Inicio": services.dashboard.get,
        "Inicio en USD": lambda: services.dashboard.get(usd),
        "Movimientos: primera página": services.movements.search,
        "Movimientos: última página": lambda: services.movements.search(offset=max(0, total - 100)),
        "Movimientos: buscar texto": lambda: services.movements.search(
            MovementFilter(search_text="volumen 12")
        ),
        "Movimientos: grupo y monto": lambda: services.movements.search(
            MovementFilter(kakeibo_group=KakeiboGroup.OPTIONAL, min_amount=Decimal(5000))
        ),
        "Recurrentes": services.recurring.get_page,
        "Tasas": services.rates.list_all,
        "Historial": lambda: open_history(""),
        "Historial: buscar texto": lambda: open_history("volumen 12"),
        "Sugerencias de un gasto": lambda: services.movements.get_habits(
            MovementKind.EXPENSE, accounts=(), categories=()
        ),
        "Plan del mes": lambda: services.plans.get_period(current),
        "Plan del mes en USD": lambda: services.plans.get_period(current, usd),
        "Presupuestos del mes": lambda: services.budgets.get_period(current),
        "Revisión Kakeibo": lambda: services.reviews.get_period(current),
        "Revisión Kakeibo en USD": lambda: services.reviews.get_period(current, usd),
        "Reporte de 12 meses": lambda: open_report(12),
        "Reporte de 36 meses": lambda: open_report(36),
        "Reporte de 36 meses: un grupo": lambda: open_report(36, group=KakeiboGroup.EXTRA),
        "Reporte de 36 meses en USD": lambda: open_report(36, usd),
    }


def file_cases(services: AppServices) -> dict[str, Callable[[], object]]:
    movements_csv = "".join(services.csv.export(CsvKind.MOVEMENTS))
    return {
        "Exportar movimientos a CSV": lambda: _discard(services.csv.export(CsvKind.MOVEMENTS)),
        "Analizar ese CSV al importar": lambda: services.csv.preview(
            CsvKind.MOVEMENTS, movements_csv
        ),
        "Crear respaldo": lambda: _discard(services.backups.create()),
    }


def _discard(pieces: Iterable[str]) -> None:
    """Read a file to its end without keeping it."""
    deque(pieces, maxlen=0)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database-url")
    parser.add_argument("--files", action="store_true", help="measure the backup and CSV files")
    args = parser.parse_args()
    engine = create_engine_from_url(args.database_url or require_database_url(load_settings()))
    session_factory = create_session_factory(engine)
    services = AppServices.build(lambda: SqlAlchemyUnitOfWork(session_factory), None)
    total = services.movements.search(limit=1).total
    cases = file_cases(services) if args.files else screen_cases(services, total)
    queries = 0

    @event.listens_for(engine, "before_cursor_execute")
    def count_query(*_: object) -> None:
        nonlocal queries
        queries += 1

    print(f"Movimientos: {total}. Mediana de varias repeticiones.")
    try:
        for name, operation in cases.items():
            start = time.perf_counter()
            operation()  # Leaves out the cost of the first connection and cold caches.
            is_slow = time.perf_counter() - start > 1
            times = []
            for _ in range(SLOW_REPETITIONS if is_slow else REPETITIONS):
                queries = 0
                start = time.perf_counter()
                operation()
                times.append(time.perf_counter() - start)
            print(
                f"{name:<32}{statistics.median(times) * 1000:>8.0f} ms{queries:>7} consultas",
                flush=True,
            )
    finally:
        engine.dispose()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
