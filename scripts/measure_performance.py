"""Time the main queries of the application. It only reads, so it works on any database.

python scripts/measure_performance.py --database-url URL
"""

from __future__ import annotations

import argparse
import statistics
import time
from collections.abc import Callable
from decimal import Decimal

from money_console.application import AppServices
from money_console.application.csv_service import CsvKind
from money_console.application.ports import MovementFilter, ReportFilter
from money_console.config.settings import load_settings, require_database_url
from money_console.domain.enums import KakeiboGroup
from money_console.domain.period import Period
from money_console.infrastructure.database import create_engine_from_url, create_session_factory
from money_console.infrastructure.unit_of_work import SqlAlchemyUnitOfWork

REPETITIONS = 5


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database-url")
    args = parser.parse_args()
    engine = create_engine_from_url(args.database_url or require_database_url(load_settings()))
    session_factory = create_session_factory(engine)
    services = AppServices.build(lambda: SqlAlchemyUnitOfWork(session_factory), None)
    current = Period.current()
    total = services.movements.search(limit=1).total

    cases: dict[str, Callable[[], object]] = {
        "Inicio": services.reports.get_overview,
        "Movimientos: primera página": services.movements.search,
        "Movimientos: última página": lambda: services.movements.search(offset=max(0, total - 100)),
        "Movimientos: buscar texto": lambda: services.movements.search(
            MovementFilter(search_text="volumen 12")
        ),
        "Movimientos: grupo y monto": lambda: services.movements.search(
            MovementFilter(kakeibo_group=KakeiboGroup.OPTIONAL, min_amount=Decimal(5000))
        ),
        "Presupuestos del mes": lambda: services.budgets.get_period(current),
        "Revisión Kakeibo": lambda: services.reviews.get_period(current),
        "Reporte de 12 meses": lambda: services.reports.generate(
            ReportFilter(current.shift(-11).start, current.end)
        ),
        "Reporte de 36 meses": lambda: services.reports.generate(
            ReportFilter(current.shift(-35).start, current.end)
        ),
        "Exportar movimientos a CSV": lambda: services.csv.export(CsvKind.MOVEMENTS),
        "Crear respaldo": services.backups.create,
    }
    print(f"Movimientos: {total}. Mediana de {REPETITIONS} repeticiones.")
    try:
        for name, operation in cases.items():
            operation()  # Leaves out the cost of the first connection and cold caches.
            times = []
            for _ in range(REPETITIONS):
                start = time.perf_counter()
                operation()
                times.append(time.perf_counter() - start)
            print(f"{name:<30}{statistics.median(times) * 1000:>8.0f} ms")
    finally:
        engine.dispose()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
