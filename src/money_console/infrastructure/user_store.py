"""Users in the schema app_system, and one schema of finances for each of them."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    Engine,
    Integer,
    MetaData,
    RowMapping,
    String,
    Table,
    Text,
    func,
    insert,
    select,
    text,
    update,
)
from sqlalchemy.exc import IntegrityError, InterfaceError, OperationalError, SQLAlchemyError

from money_console.application.errors import (
    ApplicationError,
    ConflictError,
    DatabaseUnavailableError,
)
from money_console.application.ports.user_store import AccessEvent, UserRecord
from money_console.domain.user import Role, User
from money_console.infrastructure.database import (
    FIRST_SCHEMA,
    SYSTEM_SCHEMA,
    MigrationError,
    apply_space_migrations,
)

_metadata = MetaData(schema=SYSTEM_SCHEMA)
_users = Table(
    "users",
    _metadata,
    Column("id", Integer, primary_key=True),
    Column("username", String(30)),
    Column("role", String(10)),
    Column("schema_name", String(63)),
    Column("password_hash", Text),
    Column("recovery_hash", Text),
    Column("is_active", Boolean),
    Column("failed_attempts", Integer),
    Column("locked_until", DateTime(timezone=True)),
    Column("must_change_password", Boolean),
)
_events = Table(
    "access_events",
    _metadata,
    Column("id", Integer, primary_key=True),
    Column("username", String(30)),
    Column("event", String(30)),
    Column("occurred_at", DateTime(timezone=True)),
)


@contextmanager
def _database_errors() -> Iterator[None]:
    try:
        yield
    except IntegrityError as exc:
        raise ConflictError("Ya existe un usuario con ese nombre.") from exc
    except (OperationalError, InterfaceError) as exc:
        raise DatabaseUnavailableError("No se pudo conectar a PostgreSQL.") from exc


def _to_record(row: RowMapping) -> UserRecord:
    user = User(
        row["id"],
        row["username"],
        Role(row["role"]),
        row["schema_name"],
        row["must_change_password"],
    )
    return UserRecord(
        user=user,
        password_hash=row["password_hash"],
        recovery_hash=row["recovery_hash"],
        is_active=row["is_active"],
        failed_attempts=row["failed_attempts"],
        locked_until=row["locked_until"],
    )


class SqlUserStore:
    def __init__(self, engine: Engine, *, script_location: Path) -> None:
        self._engine = engine
        self._script_location = script_location

    def has_users(self) -> bool:
        with _database_errors(), self._engine.connect() as connection:
            return connection.execute(select(_users.c.id).limit(1)).first() is not None

    def find(self, username: str) -> UserRecord | None:
        query = select(_users).where(func.lower(_users.c.username) == username.lower())
        with _database_errors(), self._engine.connect() as connection:
            row = connection.execute(query).mappings().first()
        return None if row is None else _to_record(row)

    def list_all(self) -> list[UserRecord]:
        query = select(_users).order_by(func.lower(_users.c.username))
        with _database_errors(), self._engine.connect() as connection:
            return [_to_record(row) for row in connection.execute(query).mappings()]

    def add(
        self,
        username: str,
        password_hash: str,
        recovery_hash: str,
        role: Role,
        *,
        must_change: bool = False,
    ) -> User:
        with _database_errors(), self._engine.begin() as connection:
            # Two programs open at once must not both create "the first user".
            connection.execute(text(f"LOCK TABLE {SYSTEM_SCHEMA}.users IN EXCLUSIVE MODE"))
            first = connection.execute(select(_users.c.id).limit(1)).first() is None
            user_id = connection.execute(
                insert(_users)
                .values(
                    username=username,
                    role=role.value,
                    # The real name needs the id; until then it only has to be unique.
                    schema_name=FIRST_SCHEMA if first else f"pending_{username.lower()}",
                    password_hash=password_hash,
                    recovery_hash=recovery_hash,
                    is_active=first,
                    must_change_password=must_change,
                )
                .returning(_users.c.id)
            ).scalar_one()
        if first:
            return User(user_id, username, role, FIRST_SCHEMA, must_change)
        schema = f"user_{user_id}"
        self._create_space(user_id, schema)
        return User(user_id, username, role, schema, must_change)

    def _create_space(self, user_id: int, schema: str) -> None:
        """Make the tables of a new user, and leave nothing behind if that fails."""
        mine = _users.c.id == user_id
        try:
            with self._engine.begin() as connection:
                connection.execute(text(f"CREATE SCHEMA {schema}"))
            apply_space_migrations(
                self._engine.url.render_as_string(hide_password=False),
                script_location=self._script_location,
                schema=schema,
            )
            with self._engine.begin() as connection:
                connection.execute(
                    update(_users).where(mine).values(schema_name=schema, is_active=True)
                )
        except (SQLAlchemyError, MigrationError) as exc:
            with self._engine.begin() as connection:
                connection.execute(text(f"DROP SCHEMA IF EXISTS {schema} CASCADE"))
                connection.execute(_users.delete().where(mine))
            raise ApplicationError("No se pudo crear el espacio del usuario.") from exc

    def set_secrets(
        self, user_id: int, password_hash: str, recovery_hash: str, *, must_change: bool = False
    ) -> None:
        self._update(
            user_id,
            password_hash=password_hash,
            recovery_hash=recovery_hash,
            must_change_password=must_change,
        )

    def set_role(self, user_id: int, role: Role) -> None:
        self._update(user_id, role=role.value)

    def set_active(self, user_id: int, active: bool) -> None:
        self._update(user_id, is_active=active)

    def set_failures(self, user_id: int, attempts: int, locked_until: datetime | None) -> None:
        self._update(user_id, failed_attempts=attempts, locked_until=locked_until)

    def record_event(self, username: str, event: str) -> None:
        with _database_errors(), self._engine.begin() as connection:
            connection.execute(insert(_events).values(username=username, event=event))

    def list_events(self, limit: int, *, username: str | None = None) -> list[AccessEvent]:
        same_name = func.lower(_users.c.username) == func.lower(_events.c.username)
        query = (
            select(_events.c.id, _events.c.occurred_at, _users.c.username, _events.c.event)
            .outerjoin(_users, same_name)
            .order_by(_events.c.id.desc())
            .limit(limit)
        )
        if username is not None:
            query = query.where(func.lower(_users.c.username) == username.lower())
        with _database_errors(), self._engine.connect() as connection:
            return [AccessEvent(*row) for row in connection.execute(query)]

    def _update(self, user_id: int, **values: object) -> None:
        with _database_errors(), self._engine.begin() as connection:
            connection.execute(update(_users).where(_users.c.id == user_id).values(**values))
