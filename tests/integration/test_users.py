from __future__ import annotations

from collections.abc import Iterator
from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy import Engine, text

from money_console.application import passwords
from money_console.application.auth_service import AuthenticationError, AuthService
from money_console.application.errors import ConflictError
from money_console.application.user_admin_service import UserAdminService
from money_console.bootstrap import resolve_alembic_script_location
from money_console.domain.account import Account
from money_console.domain.enums import AccountNature, AccountType, CurrencyUnit
from money_console.domain.money import Money
from money_console.domain.user import Role
from money_console.infrastructure.database import (
    apply_migrations,
    check_database_diagnostics,
    create_engine_from_url,
    create_session_factory,
)
from money_console.infrastructure.unit_of_work import SqlAlchemyUnitOfWork
from money_console.infrastructure.user_store import SqlUserStore

pytestmark = pytest.mark.integration


def _clean(engine: Engine) -> None:
    with engine.begin() as connection:
        assert connection.execute(text("SELECT current_database()")).scalar_one().endswith("_test")
        query = "SELECT nspname FROM pg_namespace WHERE nspname LIKE 'user\\_%'"
        for schema in connection.execute(text(query)).scalars().all():
            connection.execute(text(f"DROP SCHEMA {schema} CASCADE"))
        connection.execute(
            text("TRUNCATE app_system.users, app_system.access_events RESTART IDENTITY")
        )


@pytest.fixture
def store(integration_engine, session_factory, monkeypatch) -> Iterator[SqlUserStore]:
    monkeypatch.setattr(passwords, "COST", 2**4)
    _clean(integration_engine)
    yield SqlUserStore(integration_engine, script_location=resolve_alembic_script_location())
    _clean(integration_engine)


def _account_names(url: str, schema: str, *, add: str | None = None) -> list[str]:
    engine = create_engine_from_url(url, schema=schema)
    try:
        with SqlAlchemyUnitOfWork(create_session_factory(engine)) as uow:
            if add:
                uow.accounts.save(_account(add))
                uow.commit()
            return [account.name for account in uow.accounts.list_all()]
    finally:
        engine.dispose()


def _account(name: str) -> Account:
    return Account(
        name=name,
        account_type=AccountType.CASH,
        nature=AccountNature.ASSET,
        currency=CurrencyUnit.CLP,
        initial_balance=Money(Decimal(0), CurrencyUnit.CLP),
        initial_balance_date=date(2026, 1, 1),
    )


def test_each_user_only_reaches_its_own_data(store, integration_engine) -> None:
    url = integration_engine.url.render_as_string(hide_password=False)
    auth = AuthService(store)
    admin, _ = auth.create_first_admin("ana", "clave-segura")
    assert _account_names(url, admin.schema, add="De Ana") == ["De Ana"]

    other, _ = auth.create_user("Beto", "clave-segura", Role.USER)

    assert (admin.schema, other.schema) == ("public", f"user_{other.id}")
    assert _account_names(url, other.schema) == []
    assert _account_names(url, other.schema, add="De Beto") == ["De Beto"]
    assert _account_names(url, admin.schema) == ["De Ana"]
    assert auth.sign_in("beto", "clave-segura") == other
    with pytest.raises(ConflictError):
        auth.create_user("BETO", "clave-segura", Role.USER)


def test_outdated_space_of_a_user_is_detected_and_updated(store, integration_engine) -> None:
    url = integration_engine.url.render_as_string(hide_password=False)
    location = resolve_alembic_script_location()
    auth = AuthService(store)
    auth.create_first_admin("ana", "clave-segura")
    other, _ = auth.create_user("beto", "clave-segura", Role.USER)

    def diagnose():
        return check_database_diagnostics(integration_engine, script_location=location)

    assert not diagnose().pending_migrations
    with integration_engine.begin() as connection:
        connection.execute(text(f"DROP SCHEMA {other.schema} CASCADE"))
        connection.execute(text(f"CREATE SCHEMA {other.schema}"))
    assert diagnose().pending_migrations

    apply_migrations(url, script_location=location)

    assert not diagnose().pending_migrations
    assert _account_names(url, other.schema) == []


def test_accesses_never_show_a_name_that_is_not_a_user(store) -> None:
    auth = AuthService(store)
    admin, _ = auth.create_first_admin("ana", "clave-segura")
    auth.create_user("beto", "clave-segura", Role.USER)
    # Someone in a hurry may write the password where the name goes.
    for name, password in (("mi-clave-secreta", "x"), ("BETO", "equivocada")):
        with pytest.raises(AuthenticationError):
            auth.sign_in(name, password)

    everyone = UserAdminService(store, admin).recent_access()
    assert [event.username for event in everyone[:2]] == ["beto", None]
    assert "mi-clave-secreta" not in str(everyone)
    assert {event.username for event in auth.recent_access("beto")} == {"beto"}


def test_failed_space_leaves_no_user_behind(store, monkeypatch, integration_engine) -> None:
    from money_console.application.errors import ApplicationError
    from money_console.infrastructure import user_store
    from money_console.infrastructure.database import MigrationError

    auth = AuthService(store)
    auth.create_first_admin("ana", "clave-segura")

    def fail(*_: object, **__: object) -> None:
        raise MigrationError("boom")

    monkeypatch.setattr(user_store, "apply_space_migrations", fail)
    with pytest.raises(ApplicationError):
        auth.create_user("beto", "clave-segura", Role.USER)

    assert store.find("beto") is None
    with integration_engine.connect() as connection:
        query = "SELECT count(*) FROM pg_namespace WHERE nspname LIKE 'user\\_%'"
        assert connection.execute(text(query)).scalar_one() == 0


def test_administration_is_stored_and_old_databases_are_updated(store, integration_engine) -> None:
    url = integration_engine.url.render_as_string(hide_password=False)
    location = resolve_alembic_script_location()
    auth = AuthService(store)
    admin, _ = auth.create_first_admin("ana", "clave-segura")
    users = UserAdminService(store, admin)
    users.create("beto", "temporal-1", Role.USER)
    beto = store.find("beto").user
    users.set_role(beto.id, Role.ADMIN)
    users.set_active(beto.id, False)

    assert [(a.username, a.role, a.is_active) for a in users.list_all()] == [
        ("ana", Role.ADMIN, True),
        ("beto", Role.ADMIN, False),
    ]
    assert store.find("beto").user.must_change_password

    # A database from before temporary passwords.
    with integration_engine.begin() as connection:
        connection.execute(text("ALTER TABLE app_system.users DROP COLUMN must_change_password"))
        connection.execute(
            text("UPDATE app_system.alembic_version SET version_num = 'system_0001_users'")
        )
    assert check_database_diagnostics(
        integration_engine, script_location=location
    ).pending_migrations

    apply_migrations(url, script_location=location)

    assert not store.find("ana").user.must_change_password
