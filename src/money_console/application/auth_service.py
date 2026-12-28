"""Who may open the application, and as whom."""

from __future__ import annotations

import math
import re
from collections.abc import Callable
from datetime import UTC, datetime, timedelta

from money_console.application.errors import ApplicationError, ConflictError, ValidationError
from money_console.application.passwords import (
    hash_secret,
    new_recovery_code,
    normalize_recovery_code,
    verify_secret,
)
from money_console.application.ports.user_store import AccessEvent, UserRecord, UserStore
from money_console.domain.user import Role, User

USERNAME = re.compile(r"[\w.-]{3,30}")
MIN_PASSWORD = 8
FREE_ATTEMPTS = 5
FIRST_WAIT = 30
MAX_WAIT = 15 * 60
ACCESS_EVENTS_SHOWN = 200


class AuthenticationError(ApplicationError):
    """Raised when the user, the password or the recovery code are not accepted."""


class AuthService:
    def __init__(self, store: UserStore, now: Callable[[], datetime] | None = None) -> None:
        self._store = store
        self._now = now or (lambda: datetime.now(UTC))

    def needs_setup(self) -> bool:
        return not self._store.has_users()

    def create_first_admin(self, username: str, password: str) -> tuple[User, str]:
        """Return the administrator and its recovery code, which is not stored as text."""
        if not self.needs_setup():
            raise ConflictError("El administrador ya fue creado.")
        return self.create_user(username, password, Role.ADMIN)

    def create_user(
        self, username: str, password: str, role: Role, *, must_change: bool = False
    ) -> tuple[User, str]:
        username = username.strip()
        if not USERNAME.fullmatch(username):
            raise ValidationError(
                "El usuario debe tener entre 3 y 30 letras, números, puntos o guiones."
            )
        check_password(password)
        if self._store.find(username) is not None:
            raise ConflictError("Ya existe un usuario con ese nombre.")
        code = new_recovery_code()
        user = self._store.add(
            username, hash_secret(password), hash_secret(code), role, must_change=must_change
        )
        self._store.record_event(user.username, "USER_CREATED")
        return user, code

    def sign_in(self, username: str, password: str) -> User:
        record = self._allowed_record(username)
        if record is None or not verify_secret(password, record.password_hash):
            self._fail(username, record, "LOGIN_FAILED")
            raise AuthenticationError("El usuario o la contraseña no son correctos.")
        self._succeed(record, "LOGIN")
        return record.user

    def change_password(self, username: str, current: str, new_password: str) -> str | None:
        """Change one's own password.

        Leaving a temporary password also returns a new recovery code, which only the owner
        of the account gets to see.
        """
        check_password(new_password)
        if new_password == current:
            raise ValidationError("La contraseña nueva debe ser distinta de la actual.")
        record = self._allowed_record(username)
        if record is None or not verify_secret(current, record.password_hash):
            self._fail(username, record, "PASSWORD_CHANGE_FAILED")
            raise AuthenticationError("La contraseña actual no es correcta.")
        code = new_recovery_code() if record.user.must_change_password else None
        self._store.set_secrets(
            record.user.id,
            hash_secret(new_password),
            hash_secret(code) if code else record.recovery_hash,
        )
        self._succeed(record, "PASSWORD_CHANGED")
        return code

    def recover(self, username: str, code: str, new_password: str) -> str:
        """Set a new password with the recovery code, and return the code that replaces it."""
        check_password(new_password)
        record = self._allowed_record(username)
        if record is None or not verify_secret(normalize_recovery_code(code), record.recovery_hash):
            self._fail(username, record, "RECOVERY_FAILED")
            raise AuthenticationError("El usuario o el código no son correctos.")
        replacement = new_recovery_code()
        self._store.set_secrets(record.user.id, hash_secret(new_password), hash_secret(replacement))
        self._succeed(record, "RECOVERY")
        return replacement

    def recent_access(self, username: str) -> list[AccessEvent]:
        """Return when someone signed in with this user, or tried to."""
        return self._store.list_events(ACCESS_EVENTS_SHOWN, username=username)

    def _allowed_record(self, username: str) -> UserRecord | None:
        record = self._store.find(username.strip())
        if record is None or not record.is_active:
            # Take as long as for a real user, so names cannot be guessed by timing.
            hash_secret(username)
            return None
        if record.locked_until is not None and record.locked_until > self._now():
            seconds = math.ceil((record.locked_until - self._now()).total_seconds())
            raise AuthenticationError(
                f"Demasiados intentos fallidos. Espera {seconds} segundos e inténtalo de nuevo."
            )
        return record

    def _fail(self, username: str, record: UserRecord | None, event: str) -> None:
        if record is not None:
            attempts = record.failed_attempts + 1
            locked_until = None
            if attempts >= FREE_ATTEMPTS:
                wait = min(FIRST_WAIT * 2 ** min(attempts - FREE_ATTEMPTS, 10), MAX_WAIT)
                locked_until = self._now() + timedelta(seconds=wait)
            self._store.set_failures(record.user.id, attempts, locked_until)
        self._store.record_event(username.strip()[:30], event)

    def _succeed(self, record: UserRecord, event: str) -> None:
        self._store.set_failures(record.user.id, 0, None)
        self._store.record_event(record.user.username, event)


def check_password(password: str) -> None:
    if len(password) < MIN_PASSWORD:
        raise ValidationError(f"La contraseña debe tener al menos {MIN_PASSWORD} caracteres.")
