from __future__ import annotations

import pytest

from money_console.application import passwords
from money_console.application.auth_service import AuthenticationError, AuthService
from money_console.application.errors import ValidationError
from money_console.application.user_admin_service import PermissionDeniedError, UserAdminService
from money_console.domain.user import Role
from tests.unit.application.test_auth_service import FakeUserStore


@pytest.fixture(autouse=True)
def fast_hashes(monkeypatch) -> None:
    monkeypatch.setattr(passwords, "COST", 2**4)


@pytest.fixture
def store() -> FakeUserStore:
    return FakeUserStore()


@pytest.fixture
def auth(store) -> AuthService:
    return AuthService(store)


@pytest.fixture
def admin(store, auth) -> UserAdminService:
    user, _ = auth.create_first_admin("ana", "clave-segura")
    return UserAdminService(store, user)


def _account(admin: UserAdminService, name: str):
    return next(a for a in admin.list_all() if a.username == name)


def test_new_user_must_choose_a_password_and_gets_its_own_code(admin, auth) -> None:
    admin.create("beto", "temporal-1", Role.USER)
    assert _account(admin, "beto").must_change_password
    assert auth.sign_in("beto", "temporal-1").must_change_password

    with pytest.raises(ValidationError):
        auth.change_password("beto", "temporal-1", "temporal-1")
    code = auth.change_password("beto", "temporal-1", "solo-mia-123")

    assert not auth.sign_in("beto", "solo-mia-123").must_change_password
    assert auth.recover("beto", code, "otra-mas-1234")


def test_changing_the_own_password_keeps_the_recovery_code(store, auth) -> None:
    _, code = auth.create_first_admin("ana", "clave-segura")
    with pytest.raises(AuthenticationError):
        auth.change_password("ana", "mala", "nueva-clave-1")
    assert auth.change_password("ana", "clave-segura", "nueva-clave-1") is None
    assert auth.recover("ana", code, "tercera-clave")


def test_reset_password_stops_the_old_password_and_code(admin, auth) -> None:
    admin.create("beto", "temporal-1", Role.USER)
    code = auth.change_password("beto", "temporal-1", "solo-mia-123")

    admin.reset_password(_account(admin, "beto").id, "temporal-2")

    with pytest.raises(AuthenticationError):
        auth.sign_in("beto", "solo-mia-123")
    with pytest.raises(AuthenticationError):
        auth.recover("beto", code, "intrusa-1234")
    assert auth.sign_in("beto", "temporal-2").must_change_password


def test_disable_unlock_and_change_role(admin, auth) -> None:
    admin.create("beto", "temporal-1", Role.USER)
    user_id = _account(admin, "beto").id
    for _ in range(5):
        with pytest.raises(AuthenticationError):
            auth.sign_in("beto", "mala")
    assert _account(admin, "beto").is_locked
    admin.unlock(user_id)
    assert auth.sign_in("beto", "temporal-1")

    admin.set_active(user_id, False)
    with pytest.raises(AuthenticationError):
        auth.sign_in("beto", "temporal-1")
    admin.set_active(user_id, True)
    admin.set_role(user_id, Role.ADMIN)
    assert _account(admin, "beto").role is Role.ADMIN


def test_nobody_changes_their_own_account(admin) -> None:
    own = _account(admin, "ana").id
    for change in (
        lambda: admin.set_active(own, False),
        lambda: admin.set_role(own, Role.USER),
        lambda: admin.reset_password(own, "temporal-1"),
    ):
        with pytest.raises(ValidationError):
            change()


def test_only_an_active_administrator_manages_users(store, auth, admin) -> None:
    admin.create("beto", "temporal-1", Role.USER)
    beto = store.find("beto").user
    as_user = UserAdminService(store, beto)
    for attempt in (
        as_user.list_all,
        lambda: as_user.create("carla", "temporal-1", Role.ADMIN),
        lambda: as_user.set_role(1, Role.USER),
        lambda: as_user.reset_password(1, "temporal-9"),
        as_user.recent_access,
    ):
        with pytest.raises(PermissionDeniedError):
            attempt()

    # Losing the role takes effect at once, even with the window already open.
    admin.set_role(beto.id, Role.ADMIN)
    second = UserAdminService(store, store.find("beto").user)
    assert second.list_all()
    admin.set_role(beto.id, Role.USER)
    with pytest.raises(PermissionDeniedError):
        second.list_all()
