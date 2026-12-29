from __future__ import annotations

from dataclasses import replace
from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from money_console.application.ports import MovementFilter
from money_console.domain.account import Account
from money_console.domain.category import Category
from money_console.domain.enums import (
    AccountNature,
    AccountType,
    CurrencyUnit,
    KakeiboGroup,
    MovementDirection,
    MovementKind,
)
from money_console.domain.money import Money
from money_console.domain.movement import Movement
from money_console.domain.tag import Tag
from money_console.infrastructure.account_repository import AccountRepository
from money_console.infrastructure.category_repository import CategoryRepository
from money_console.infrastructure.models import AuditEvent
from money_console.infrastructure.movement_repository import MovementRepository
from money_console.infrastructure.tag_repository import TagRepository


def _actions(session: Session, entity_type: str) -> list[str]:
    stmt = (
        select(AuditEvent.action)
        .where(AuditEvent.entity_type == entity_type)
        .order_by(AuditEvent.id)
    )
    return list(session.scalars(stmt))


def _account() -> Account:
    return Account(
        name="Efectivo",
        account_type=AccountType.CASH,
        nature=AccountNature.ASSET,
        currency=CurrencyUnit.CLP,
        initial_balance=Money(Decimal("0"), CurrencyUnit.CLP),
        initial_balance_date=date(2026, 1, 1),
    )


def _income(account_id: int, description: str) -> Movement:
    return Movement(
        account_id=account_id,
        kind=MovementKind.INCOME,
        direction=MovementDirection.INFLOW,
        amount=Money(Decimal("1000"), CurrencyUnit.CLP),
        occurred_on=date(2026, 1, 5),
        description=description,
    )


@pytest.mark.integration
def test_only_what_changed_is_audited_as_an_update(db_session: Session) -> None:
    for repository, entity in (
        (AccountRepository(db_session), _account()),
        (CategoryRepository(db_session), Category("Ocio", KakeiboGroup.OPTIONAL)),
        (TagRepository(db_session), Tag(name="viaje")),
    ):
        saved = repository.save(entity)
        repository.save(saved)
        assert _actions(db_session, type(entity).__name__) == ["CREATE"]
        repository.save(replace(saved, name="Otro nombre"))
        assert _actions(db_session, type(entity).__name__) == ["CREATE", "UPDATE"]


@pytest.mark.integration
def test_movement_audit_action_is_inferred(db_session: Session) -> None:
    account = AccountRepository(db_session).save(_account())
    repo = MovementRepository(db_session)
    movement = repo.save(_income(account.id, "Bono"))
    movement = repo.save(replace(movement, description="Aguinaldo"))
    movement.soft_delete()
    repo.save(movement)
    movement.restore()
    repo.save(movement)

    assert _actions(db_session, "Movement") == ["CREATE", "UPDATE", "SOFT_DELETE", "RESTORE"]


@pytest.mark.integration
def test_search_ignores_accents_case_and_order(db_session: Session) -> None:
    account = AccountRepository(db_session).save(_account())
    movements = MovementRepository(db_session)
    for description in ("Café con leche", "CAFÉ", "Leche", "Año nuevo"):
        movements.save(_income(account.id, description))

    def find(text: str) -> set[str | None]:
        return {m.description for m in movements.search(MovementFilter(search_text=text))}

    assert find("cafe") == find("CAFÉ") == {"Café con leche", "CAFÉ"}
    assert find("leche caf") == {"Café con leche"}
    assert find("ano") == {"Año nuevo"}
    assert find("  ") == {"Café con leche", "CAFÉ", "Leche", "Año nuevo"}


@pytest.mark.integration
def test_search_treats_wildcards_literally(db_session: Session) -> None:
    account = AccountRepository(db_session).save(_account())
    movements = MovementRepository(db_session)
    movements.save(_income(account.id, "Bono 50% extra"))
    movements.save(_income(account.id, "Sueldo"))
    assert [m.description for m in movements.search(MovementFilter(search_text="%"))] == [
        "Bono 50% extra"
    ]

    categories = CategoryRepository(db_session)
    categories.save(Category(name="Educación", kakeibo_group=KakeiboGroup.CULTURE))
    assert categories.get_by_name("EDUCACIÓN") is not None
    assert categories.get_by_name("E%") is None
