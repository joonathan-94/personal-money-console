from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session, sessionmaker

from money_console.application.base_seed import apply_base_seed
from money_console.config.settings import load_settings, require_database_url
from money_console.domain.account import Account
from money_console.domain.enums import AccountNature, AccountType, KakeiboGroup
from money_console.domain.money import CurrencyUnit, Money
from money_console.domain.tag import Tag
from money_console.infrastructure.account_repository import AccountRepository
from money_console.infrastructure.category_repository import CategoryRepository
from money_console.infrastructure.database import apply_migrations
from money_console.infrastructure.tag_repository import TagRepository


@pytest.fixture(scope="session")
def integration_engine():
    settings = load_settings()
    try:
        url = require_database_url(settings)
    except Exception:
        pytest.skip("Database URL not configured for integration tests.")

    if not url.endswith("_test"):
        pytest.raises(ValueError, match="test")
        pytest.skip("Integration tests must use a database ending in _test.")

    engine = create_engine(url)
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
    except Exception as exc:
        pytest.skip(f"PostgreSQL test database not reachable: {exc}")

    apply_migrations(url)
    return engine


@pytest.fixture
def db_session(integration_engine) -> Session:
    session_maker = sessionmaker(bind=integration_engine, autoflush=False, expire_on_commit=False)
    session = session_maker()
    try:
        yield session
    finally:
        session.rollback()
        session.execute(
            text("TRUNCATE accounts, categories, tags, audit_events RESTART IDENTITY CASCADE")
        )
        session.commit()
        session.close()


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
    repo.save(fetched)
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
