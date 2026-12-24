from __future__ import annotations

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
def test_catalog_updates_are_audited_as_updates(db_session: Session) -> None:
    accounts = AccountRepository(db_session)
    accounts.save(accounts.save(_account()))
    categories = CategoryRepository(db_session)
    categories.save(categories.save(Category(name="Ocio", kakeibo_group=KakeiboGroup.OPTIONAL)))
    tags = TagRepository(db_session)
    tags.save(tags.save(Tag(name="viaje")))

    for entity_type in ("Account", "Category", "Tag"):
        assert _actions(db_session, entity_type) == ["CREATE", "UPDATE"]


@pytest.mark.integration
def test_movement_audit_action_is_inferred(db_session: Session) -> None:
    account = AccountRepository(db_session).save(_account())
    repo = MovementRepository(db_session)
    movement = repo.save(_income(account.id, "Bono"))
    repo.save(movement)
    movement.soft_delete()
    repo.save(movement)
    movement.restore()
    repo.save(movement)

    assert _actions(db_session, "Movement") == ["CREATE", "UPDATE", "SOFT_DELETE", "RESTORE"]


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
