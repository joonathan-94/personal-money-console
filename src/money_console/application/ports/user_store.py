from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Protocol

from money_console.domain.user import Role, User


@dataclass(frozen=True, slots=True)
class UserRecord:
    user: User
    password_hash: str
    recovery_hash: str
    is_active: bool
    failed_attempts: int
    locked_until: datetime | None


@dataclass(frozen=True, slots=True)
class AccessEvent:
    id: int
    occurred_at: datetime
    username: str | None
    """None when nobody has that name: it could be a password typed in the wrong field."""
    event: str


class UserStore(Protocol):
    def has_users(self) -> bool: ...

    def find(self, username: str) -> UserRecord | None:
        """Look up a user, ignoring upper and lower case."""

    def list_all(self) -> list[UserRecord]: ...

    def add(
        self,
        username: str,
        password_hash: str,
        recovery_hash: str,
        role: Role,
        *,
        must_change: bool = False,
    ) -> User:
        """Create the user and its space; the first one keeps the existing data."""

    def set_secrets(
        self, user_id: int, password_hash: str, recovery_hash: str, *, must_change: bool = False
    ) -> None: ...

    def set_role(self, user_id: int, role: Role) -> None: ...

    def set_active(self, user_id: int, active: bool) -> None: ...

    def set_failures(self, user_id: int, attempts: int, locked_until: datetime | None) -> None: ...

    def record_event(self, username: str, event: str) -> None: ...

    def list_events(self, limit: int, *, username: str | None = None) -> list[AccessEvent]:
        """Return the newest events first, of one user or of everyone."""
