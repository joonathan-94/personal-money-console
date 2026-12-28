"""People who use the application, each one with separate finances."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum


class Role(StrEnum):
    ADMIN = "ADMIN"
    USER = "USER"


@dataclass(frozen=True, slots=True)
class User:
    id: int
    username: str
    role: Role
    schema: str
    """PostgreSQL schema that holds the finances of this user."""
    must_change_password: bool = False
    """The password was set by an administrator and is only good to choose another."""
