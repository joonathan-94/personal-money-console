"""Create an empty database, as the assistant does, and print its URL.

It is for scripts/check_installer.ps1. PostgreSQL must run on this computer.

python scripts/create_check_database.py --admin-password PASSWORD
"""

from __future__ import annotations

import argparse

from sqlalchemy.engine import URL

from money_console.infrastructure.database import apply_migrations
from money_console.infrastructure.provisioning import DatabaseRequest, create_database

NAME = "money_console_installer_test"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--admin-password", required=True)
    parser.add_argument("--port", type=int, default=5432)
    args = parser.parse_args()
    request = DatabaseRequest("localhost", args.port, NAME, NAME)
    password = create_database(request, "postgres", args.admin_password)
    url = URL.create(
        "postgresql+psycopg", request.user, password, request.host, request.port, request.database
    ).render_as_string(hide_password=False)
    apply_migrations(url)
    print(url)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
