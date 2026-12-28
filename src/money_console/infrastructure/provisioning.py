"""Creates the database of the application with the administrator of PostgreSQL."""

from __future__ import annotations

import secrets
from dataclasses import dataclass, field
from typing import Any

import psycopg
from psycopg import errors, sql

from money_console.application.errors import ApplicationError
from money_console.infrastructure.database import explain_connection_error

MAINTENANCE_DATABASE = "postgres"
CONNECT_TIMEOUT = 5


class ProvisioningError(ApplicationError):
    """Raised when the database could not be created; nothing is left halfway."""


@dataclass(frozen=True, slots=True)
class DatabaseRequest:
    """What to create. Without `password`, a new user gets a random one."""

    host: str
    port: int
    database: str
    user: str
    password: str = field(default="", repr=False)


def create_database(request: DatabaseRequest, admin_user: str, admin_password: str) -> str:
    """Create the user, when it is missing, and an empty database that belongs to it.

    Existing users and databases are never modified. Returns the password of the user.
    """
    try:
        with _connect(request, admin_user, admin_password) as admin:
            if _exists(admin, "pg_database", "datname", request.database):
                raise ProvisioningError(
                    f"La base «{request.database}» ya existe y no se modificó. Para usarla, "
                    "cancela, escribe su contraseña y pulsa «Probar conexión»."
                )
            is_new_user = not _exists(admin, "pg_roles", "rolname", request.user)
            if is_new_user:
                password = request.password or secrets.token_urlsafe(24)
                _create_user(admin, request.user, password)
            else:
                password = request.password
                _check_password(request)
            try:
                # template0 accepts UTF-8 whatever the encoding of the server.
                admin.execute(
                    sql.SQL(
                        "CREATE DATABASE {} OWNER {} ENCODING 'UTF8' TEMPLATE template0"
                    ).format(sql.Identifier(request.database), sql.Identifier(request.user))
                )
            except psycopg.Error:
                if is_new_user:
                    admin.execute(sql.SQL("DROP ROLE {}").format(sql.Identifier(request.user)))
                raise
    except errors.InsufficientPrivilege as exc:
        raise ProvisioningError(
            f"El usuario «{admin_user}» no tiene permiso para crear bases de datos. "
            "Usa el administrador de PostgreSQL, que suele llamarse «postgres»."
        ) from exc
    except psycopg.Error as exc:
        cause = explain_connection_error(str(exc)) or str(exc).strip()
        raise ProvisioningError(f"No se pudo crear la base de datos. {cause}") from exc
    return password


def _connect(
    request: DatabaseRequest, user: str, password: str
) -> psycopg.Connection[tuple[Any, ...]]:
    return psycopg.connect(
        host=request.host,
        port=request.port,
        dbname=MAINTENANCE_DATABASE,
        user=user,
        password=password,
        connect_timeout=CONNECT_TIMEOUT,
        application_name="money_console",
        autocommit=True,  # CREATE DATABASE cannot run inside a transaction.
    )


def _exists(
    connection: psycopg.Connection[tuple[Any, ...]], catalog: str, column: str, name: str
) -> bool:
    query = sql.SQL("SELECT 1 FROM {} WHERE {} = %s").format(
        sql.Identifier(catalog), sql.Identifier(column)
    )
    return connection.execute(query, (name,)).fetchone() is not None


def _create_user(connection: psycopg.Connection[tuple[Any, ...]], user: str, password: str) -> None:
    # Sending the hash keeps the password out of the logs of the server.
    encrypted = connection.pgconn.encrypt_password(
        password.encode(), user.encode(), b"scram-sha-256"
    ).decode()
    connection.execute(
        sql.SQL("CREATE ROLE {} LOGIN PASSWORD {}").format(
            sql.Identifier(user), sql.Literal(encrypted)
        )
    )


def _check_password(request: DatabaseRequest) -> None:
    try:
        _connect(request, request.user, request.password).close()
    except psycopg.OperationalError as exc:
        raise ProvisioningError(
            f"El usuario «{request.user}» ya existe en PostgreSQL. Cancela y escribe su "
            "contraseña en la ventana anterior, o elige otro nombre de usuario."
        ) from exc
