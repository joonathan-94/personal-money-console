from __future__ import annotations

from collections.abc import Iterator
from dataclasses import replace

import pytest
from sqlalchemy import Engine, text

from money_console.bootstrap import resolve_alembic_script_location
from money_console.infrastructure import provisioning
from money_console.infrastructure.database import (
    apply_migrations,
    check_database_diagnostics,
    create_engine_from_url,
)
from money_console.infrastructure.provisioning import (
    DatabaseRequest,
    ProvisioningError,
    create_database,
)

pytestmark = pytest.mark.integration

USER = "provisioning_user_test"
DATABASES = ("provisioning_one_test", "provisioning_two_test")


@pytest.fixture
def admin(integration_engine: Engine) -> Iterator[Engine]:
    """Administrator of the server; only where the test user is one, as in CI."""
    engine = integration_engine.execution_options(isolation_level="AUTOCOMMIT")
    with engine.connect() as connection:
        if not connection.scalar(text("SELECT rolsuper FROM pg_roles WHERE rolname = user")):
            pytest.skip("The test user cannot create databases.")
        names = connection.scalars(text("SELECT datname FROM pg_database")).all()
        assert not set(DATABASES) & set(names), "Leftovers of another run: check them first."
    yield engine
    with engine.connect() as connection:
        for name in DATABASES:
            connection.execute(text(f"DROP DATABASE IF EXISTS {name}"))
        connection.execute(text(f"DROP ROLE IF EXISTS {USER}"))


def _names(admin: Engine) -> tuple[set[str], set[str]]:
    with admin.connect() as connection:
        return (
            set(connection.scalars(text("SELECT datname FROM pg_database"))),
            set(connection.scalars(text("SELECT rolname FROM pg_roles"))),
        )


def test_create_the_database_and_its_user(admin: Engine) -> None:
    url = admin.url
    credentials = (url.username, url.password)
    first = DatabaseRequest(url.host, url.port, DATABASES[0], USER)
    before = _names(admin)

    with pytest.raises(ProvisioningError, match="contraseña no son correctos"):
        create_database(first, url.username, "mala")
    with pytest.raises(ProvisioningError, match="no responde"):
        create_database(replace(first, port=1), *credentials)
    assert _names(admin) == before

    password = create_database(first, *credentials)
    assert len(password) >= 24
    new_url = url.set(username=USER, password=password, database=DATABASES[0])
    text_url = new_url.render_as_string(hide_password=False)
    apply_migrations(text_url, script_location=resolve_alembic_script_location())
    engine = create_engine_from_url(text_url)
    diagnostics = check_database_diagnostics(
        engine, script_location=resolve_alembic_script_location()
    )
    with engine.connect() as connection:
        assert connection.scalar(text("SHOW server_encoding")) == "UTF8"
        assert not connection.scalar(
            text("SELECT rolsuper OR rolcreatedb FROM pg_roles WHERE rolname = user")
        )
    engine.dispose()
    assert diagnostics.available and not diagnostics.pending_migrations

    # What already exists is never touched.
    with pytest.raises(ProvisioningError, match="ya existe y no se modificó"):
        create_database(first, *credentials)
    second = replace(first, database=DATABASES[1])
    with pytest.raises(ProvisioningError, match="ya existe en PostgreSQL"):
        create_database(replace(second, password="otra"), *credentials)
    assert DATABASES[1] not in _names(admin)[0]
    assert create_database(replace(second, password=password), *credentials) == password
    assert DATABASES[1] in _names(admin)[0]


def test_only_an_administrator_can_create(admin: Engine) -> None:
    url = admin.url
    first = DatabaseRequest(url.host, url.port, DATABASES[0], USER)
    password = create_database(first, url.username, url.password)
    before = _names(admin)
    other = replace(first, database=DATABASES[1], user="provisioning_other_test")
    with pytest.raises(ProvisioningError, match="no tiene permiso"):
        create_database(other, USER, password)
    assert _names(admin) == before


def test_a_failure_leaves_no_user_behind(admin: Engine, monkeypatch) -> None:
    url = admin.url
    with admin.connect() as connection:
        connection.execute(text(f"CREATE DATABASE {DATABASES[0]}"))
    before = _names(admin)
    # As if another program had created the database right after checking its name.
    monkeypatch.setattr(provisioning, "_exists", lambda *_args: False)
    with pytest.raises(ProvisioningError, match="No se pudo crear"):
        create_database(
            DatabaseRequest(url.host, url.port, DATABASES[0], USER), url.username, url.password
        )
    assert _names(admin) == before
