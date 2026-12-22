from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy.orm import Session

from money_console.application.base_seed import apply_base_seed
from money_console.domain.account import Account
from money_console.domain.enums import AccountNature, AccountType, KakeiboGroup
from money_console.domain.money import CurrencyUnit, Money
from money_console.domain.tag import Tag
from money_console.infrastructure.account_repository import AccountRepository
from money_console.infrastructure.audit import AuditAction
from money_console.infrastructure.category_repository import CategoryRepository
from money_console.infrastructure.tag_repository import TagRepository


@pytest.mark.integration
def test_account_repository_crud(db_session: Session) -> None:
    repo = AccountRepository(db_session)
    acc = Account(
        name="Cuenta Vista",
        account_type=AccountType.CHECKING,
        nature=AccountNature.ASSET,
        currency=CurrencyUnit.CLP,
        initial_balance=Money(Decimal("500000"), CurrencyUnit.CLP),
        initial_balance_date=date(2026, 1, 1),
    )
    saved = repo.save(acc)
    assert saved.id is not None
    assert saved.uuid is not None

    fetched = repo.get_by_id(saved.id)
    assert fetched is not None
    assert fetched.name == "Cuenta Vista"
    assert fetched.initial_balance.amount == Decimal("500000")

    # Deactivation
    fetched.deactivate()
    repo.save(fetched, audit_action=AuditAction.DEACTIVATE)
    active_list = repo.list_all(active_only=True)
    assert len(active_list) == 0

    all_list = repo.list_all(active_only=False)
    assert len(all_list) == 1
    assert all_list[0].is_active is False


@pytest.mark.integration
def test_category_repository_and_base_seed(db_session: Session) -> None:
    seed_result = apply_base_seed(db_session)
    assert seed_result["created"] == 11
    assert seed_result["existing"] == 0

    # Idempotency
    seed_result_second = apply_base_seed(db_session)
    assert seed_result_second["created"] == 0
    assert seed_result_second["existing"] == 11

    repo = CategoryRepository(db_session)
    categories = repo.list_all()
    assert len(categories) == 11
    assert any(
        c.name == "Alimentación" and c.kakeibo_group is KakeiboGroup.SURVIVAL for c in categories
    )


@pytest.mark.integration
def test_tag_repository_crud(db_session: Session) -> None:
    repo = TagRepository(db_session)
    tag = Tag(name="  Viaje  ")
    saved = repo.save(tag)
    assert saved.name == "viaje"

    fetched = repo.get_by_name("VIAJE")
    assert fetched is not None
    assert fetched.id == saved.id
