"""Create the suggested categories: python -m money_console.infrastructure.seeds.base"""

from __future__ import annotations

import argparse
from collections.abc import Sequence

from money_console.application.category_service import CategoryService
from money_console.config.settings import load_settings, require_database_url
from money_console.infrastructure.database import create_engine_from_url, create_session_factory
from money_console.infrastructure.unit_of_work import SqlAlchemyUnitOfWork


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Create the suggested Kakeibo categories.")
    parser.add_argument(
        "--database-url",
        help="Target database. Defaults to the configured MONEY_CONSOLE_DATABASE_URL.",
    )
    args = parser.parse_args(argv)
    engine = create_engine_from_url(args.database_url or require_database_url(load_settings()))
    try:
        session_factory = create_session_factory(engine)
        result = CategoryService(lambda: SqlAlchemyUnitOfWork(session_factory)).apply_base_seed()
    finally:
        engine.dispose()
    print(f"Base seed applied: {result.created} created, {result.existing} already present.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
