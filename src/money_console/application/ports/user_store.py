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


class UserStore(Protocol):
    def has_users(self) -> bool: ...

    def find(self, username: str) -> UserRecord | None:
        """Look up a user, ignoring upper and lower case."""

    def add(self, username: str, password_hash: str, recovery_hash: str, role: Role) -> User:
        """Create the user and its space; the first one keeps the existing data."""

    def set_secrets(self, user_id: int, password_hash: str, recovery_hash: str) -> None: ...

    def set_failures(self, user_id: int, attempts: int, locked_until: datetime | None) -> None: ...

    def record_event(self, username: str, event: str) -> None: ...
