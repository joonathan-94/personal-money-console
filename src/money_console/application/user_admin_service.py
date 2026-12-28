"""What an administrator can do with the users. None of it reaches their finances."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime

from money_console.application.auth_service import ACCESS_EVENTS_SHOWN, AuthService, check_password
from money_console.application.errors import NotFoundError, ValidationError
from money_console.application.passwords import hash_secret, new_recovery_code
from money_console.application.ports.user_store import AccessEvent, UserRecord, UserStore
from money_console.domain.user import Role, User


class PermissionDeniedError(ValidationError):
    """Raised when someone who is not an administrator manages users."""


@dataclass(frozen=True, slots=True)
class UserAccount:
    id: int
    username: str
    role: Role
    is_active: bool
    is_locked: bool
    must_change_password: bool


class UserAdminService:
    """Every operation checks again that `actor` is still an active administrator.

    Nobody can change their own account here, so there is always one administrator left.
    """

    def __init__(
        self, store: UserStore, actor: User, now: Callable[[], datetime] | None = None
    ) -> None:
        self._store = store
        self._actor = actor
        self._now = now or (lambda: datetime.now(UTC))

    def list_all(self) -> list[UserAccount]:
        self._require_admin()
        return [
            UserAccount(
                id=record.user.id,
                username=record.user.username,
                role=record.user.role,
                is_active=record.is_active,
                is_locked=record.locked_until is not None and record.locked_until > self._now(),
                must_change_password=record.user.must_change_password,
            )
            for record in self._store.list_all()
        ]

    def create(self, username: str, temporary_password: str, role: Role) -> None:
        self._require_admin()
        auth = AuthService(self._store, self._now)
        # The recovery code is discarded: the user gets one when choosing a password.
        auth.create_user(username, temporary_password, role, must_change=True)

    def reset_password(self, user_id: int, temporary_password: str) -> None:
        target = self._other(user_id)
        check_password(temporary_password)
        self._store.set_secrets(
            user_id,
            hash_secret(temporary_password),
            hash_secret(new_recovery_code()),  # The old code stops working.
            must_change=True,
        )
        self._store.set_failures(user_id, 0, None)
        self._record(target, "PASSWORD_RESET")

    def unlock(self, user_id: int) -> None:
        target = self._other(user_id)
        self._store.set_failures(user_id, 0, None)
        self._record(target, "UNLOCKED")

    def set_active(self, user_id: int, active: bool) -> None:
        target = self._other(user_id)
        self._store.set_active(user_id, active)
        self._record(target, "ENABLED" if active else "DISABLED")

    def set_role(self, user_id: int, role: Role) -> None:
        target = self._other(user_id)
        self._store.set_role(user_id, role)
        self._record(target, f"ROLE_{role.value}")

    def recent_access(self) -> list[AccessEvent]:
        """Return the sign-ins and changes of every user, never what they do with their money."""
        self._require_admin()
        return self._store.list_events(ACCESS_EVENTS_SHOWN)

    def _require_admin(self) -> None:
        record = self._store.find(self._actor.username)
        if record is None or not record.is_active or record.user.role is not Role.ADMIN:
            raise PermissionDeniedError("Solo un administrador puede gestionar usuarios.")

    def _other(self, user_id: int) -> UserRecord:
        self._require_admin()
        if user_id == self._actor.id:
            raise ValidationError(
                "No puedes hacer este cambio en tu propio usuario. "
                "Para tu contraseña usa Archivo > Cambiar contraseña."
            )
        for record in self._store.list_all():
            if record.user.id == user_id:
                return record
        raise NotFoundError("El usuario no existe.")

    def _record(self, target: UserRecord, event: str) -> None:
        self._store.record_event(target.user.username, event)
