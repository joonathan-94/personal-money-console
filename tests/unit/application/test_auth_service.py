from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest

from money_console.application import passwords
from money_console.application.auth_service import AuthenticationError, AuthService
from money_console.application.errors import ConflictError, ValidationError
from money_console.application.ports.user_store import AccessEvent, UserRecord
from money_console.domain.user import Role, User


class FakeUserStore:
    def __init__(self) -> None:
        self.records: dict[str, UserRecord] = {}
        self.events: list[tuple[str, str]] = []

    def has_users(self) -> bool:
        return bool(self.records)

    def find(self, username: str) -> UserRecord | None:
        return self.records.get(username.lower())

    def list_all(self) -> list[UserRecord]:
        return [self.records[name] for name in sorted(self.records)]

    def add(
        self,
        username: str,
        password_hash: str,
        recovery_hash: str,
        role: Role,
        *,
        must_change: bool = False,
    ) -> User:
        number = len(self.records) + 1
        schema = "public" if number == 1 else f"user_{number}"
        user = User(number, username, role, schema, must_change)
        self.records[username.lower()] = UserRecord(
            user, password_hash, recovery_hash, True, 0, None
        )
        return user

    def set_secrets(
        self, user_id: int, password_hash: str, recovery_hash: str, *, must_change: bool = False
    ) -> None:
        self._change(user_id, password_hash=password_hash, recovery_hash=recovery_hash)
        self._change_user(user_id, must_change_password=must_change)

    def set_role(self, user_id: int, role: Role) -> None:
        self._change_user(user_id, role=role)

    def set_active(self, user_id: int, active: bool) -> None:
        self._change(user_id, is_active=active)

    def _change_user(self, user_id: int, **values: object) -> None:
        for record in list(self.records.values()):
            if record.user.id == user_id:
                self._change(user_id, user=replace(record.user, **values))

    def set_failures(self, user_id: int, attempts: int, locked_until: datetime | None) -> None:
        self._change(user_id, failed_attempts=attempts, locked_until=locked_until)

    def record_event(self, username: str, event: str) -> None:
        self.events.append((username, event))

    def list_events(self, limit: int, *, username: str | None = None) -> list[AccessEvent]:
        found = [
            AccessEvent(number, Clock().now, name, event)
            for number, (name, event) in enumerate(self.events)
            if username in (None, name)
        ]
        return found[::-1][:limit]

    def _change(self, user_id: int, **values: object) -> None:
        for key, record in self.records.items():
            if record.user.id == user_id:
                self.records[key] = replace(record, **values)


class Clock:
    def __init__(self) -> None:
        self.now = datetime(2026, 1, 1, tzinfo=UTC)

    def __call__(self) -> datetime:
        return self.now


@pytest.fixture(autouse=True)
def fast_hashes(monkeypatch) -> None:
    monkeypatch.setattr(passwords, "COST", 2**4)


@pytest.fixture
def clock() -> Clock:
    return Clock()


@pytest.fixture
def store() -> FakeUserStore:
    return FakeUserStore()


@pytest.fixture
def auth(store, clock) -> AuthService:
    return AuthService(store, clock)


def test_first_user_is_the_administrator_and_keeps_the_existing_data(auth, store) -> None:
    assert auth.needs_setup()
    user, code = auth.create_first_admin(" Ana ", "clave-segura")
    assert (user.username, user.role, user.schema) == ("Ana", Role.ADMIN, "public")
    assert not auth.needs_setup()
    record = store.find("ana")
    assert "clave-segura" not in record.password_hash
    assert code not in record.recovery_hash
    with pytest.raises(ConflictError):
        auth.create_first_admin("otra", "clave-segura")


@pytest.mark.parametrize(("username", "password"), [("a", "clave-segura"), ("ana", "corta")])
def test_weak_credentials_are_rejected(auth, username, password) -> None:
    with pytest.raises(ValidationError):
        auth.create_first_admin(username, password)


def test_sign_in_ignores_the_case_of_the_name_but_not_of_the_password(auth) -> None:
    auth.create_first_admin("Ana", "Clave-Segura")
    assert auth.sign_in("ANA", "Clave-Segura").username == "Ana"
    with pytest.raises(AuthenticationError):
        auth.sign_in("Ana", "clave-segura")
    with pytest.raises(AuthenticationError):
        auth.sign_in("nadie", "Clave-Segura")


def test_repeated_failures_make_the_user_wait_longer_each_time(auth, clock) -> None:
    auth.create_first_admin("ana", "clave-segura")

    def fail() -> str:
        with pytest.raises(AuthenticationError) as error:
            auth.sign_in("ana", "mala")
        return str(error.value)

    for _ in range(5):
        fail()
    assert "Espera 30 segundos" in fail()
    with pytest.raises(AuthenticationError, match="Espera"):
        auth.sign_in("ana", "clave-segura")  # Not even the right one while waiting.
    clock.now += timedelta(seconds=30)
    fail()
    assert "Espera 60 segundos" in fail()
    clock.now += timedelta(seconds=60)
    assert auth.sign_in("ana", "clave-segura")
    assert "no son correctos" in fail()  # The count starts again.


def test_recovery_code_changes_the_password_only_once(auth) -> None:
    _, code = auth.create_first_admin("ana", "clave-segura")
    typed = code.lower().replace("-", " ")
    new_code = auth.recover("ana", typed, "otra-clave-1")
    assert new_code != code
    assert auth.sign_in("ana", "otra-clave-1")
    with pytest.raises(AuthenticationError):
        auth.recover("ana", code, "tercera-clave")
    assert auth.recover("ana", new_code, "tercera-clave")


def test_inactive_user_cannot_enter(auth, store) -> None:
    auth.create_first_admin("ana", "clave-segura")
    store.records["ana"] = replace(store.records["ana"], is_active=False)
    with pytest.raises(AuthenticationError):
        auth.sign_in("ana", "clave-segura")
