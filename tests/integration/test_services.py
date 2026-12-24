from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy.orm import Session, sessionmaker

from money_console.application import AccountInput, AppServices, MovementInput
from money_console.application.errors import ConflictError, ValidationError
from money_console.application.ports import MovementFilter
from money_console.domain.balance_calculator import BalanceCalculator
from money_console.domain.category import Category
from money_console.domain.enums import (
    AccountType,
    CurrencyUnit,
    KakeiboGroup,
    MovementDirection,
    MovementKind,
)
from money_console.infrastructure.unit_of_work import SqlAlchemyUnitOfWork

pytestmark = pytest.mark.integration


@pytest.fixture
def services(session_factory: sessionmaker[Session]) -> AppServices:
    return AppServices.build(lambda: SqlAlchemyUnitOfWork(session_factory), None)


def _create_account(services: AppServices, name: str = "Efectivo"):
    return services.accounts.create(
        AccountInput(
            name=name,
            account_type=AccountType.CASH,
            currency=CurrencyUnit.CLP,
            initial_balance=Decimal("1000"),
            initial_balance_date=date(2026, 1, 1),
        )
    )


def test_uncommitted_work_is_discarded(session_factory, services) -> None:
    with SqlAlchemyUnitOfWork(session_factory) as uow:
        uow.categories.save(Category(name="Ocio", kakeibo_group=KakeiboGroup.OPTIONAL))
    assert services.categories.list_all() == ()


def test_database_errors_become_application_errors(session_factory, services) -> None:
    services.categories.create("Ocio", KakeiboGroup.OPTIONAL)
    with pytest.raises(ConflictError), SqlAlchemyUnitOfWork(session_factory) as uow:
        uow.categories.save(Category(name="OCIO", kakeibo_group=KakeiboGroup.OPTIONAL))

    account = _create_account(services)
    with pytest.raises(ValidationError):
        services.movements.create(
            MovementInput(
                account.id, MovementKind.INCOME, Decimal("1000000000000000"), date(2026, 1, 1)
            )
        )


def test_sql_balance_matches_the_domain_calculator(session_factory, services) -> None:
    account = _create_account(services)
    untouched = _create_account(services, "Alcancía")
    category = services.categories.create("Ocio", KakeiboGroup.OPTIONAL)
    day = date(2026, 1, 5)
    services.movements.create(MovementInput(account.id, MovementKind.INCOME, Decimal("500"), day))
    services.movements.create(
        MovementInput(
            account.id, MovementKind.EXPENSE, Decimal("200"), day, category_id=category.id
        )
    )
    services.movements.create(
        MovementInput(
            account.id,
            MovementKind.ADJUSTMENT,
            Decimal("50"),
            day,
            direction=MovementDirection.OUTFLOW,
        )
    )
    deleted = services.movements.create(
        MovementInput(account.id, MovementKind.INCOME, Decimal("9999"), day)
    )
    services.movements.delete(deleted.id)

    with SqlAlchemyUnitOfWork(session_factory) as uow:
        expected = BalanceCalculator.calculate_balance(
            uow.accounts.get_by_id(account.id),
            uow.movements.search(MovementFilter(include_deleted=True)),
        )
    assert expected.amount == Decimal("1250")
    balances = {a.id: a.balance for a in services.accounts.list_all()}
    assert balances[account.id] == expected
    assert balances[untouched.id].amount == Decimal("1000")


def test_tags_filters_and_pages(services) -> None:
    account = _create_account(services)
    category = services.categories.create("Ocio", KakeiboGroup.OPTIONAL)
    tags = [services.tags.create(name) for name in ("viaje", "amigos")]
    data = MovementInput(
        account.id,
        MovementKind.EXPENSE,
        Decimal("100"),
        date(2026, 1, 5),
        category_id=category.id,
        tag_ids=frozenset(tag.id for tag in tags),
    )
    movement = services.movements.create(data)
    assert [tag.name for tag in services.movements.get(movement.id).tags] == ["amigos", "viaje"]

    for day in (6, 7):
        services.movements.create(
            MovementInput(account.id, MovementKind.INCOME, Decimal("10"), date(2026, 1, day))
        )
    page = services.movements.search(limit=2)
    assert [item.occurred_on.day for item in page.items] == [7, 6]
    assert page.total == 3
    assert [i.id for i in services.movements.search(limit=2, offset=2).items] == [movement.id]
    by_group = services.movements.search(MovementFilter(kakeibo_group=KakeiboGroup.OPTIONAL))
    assert (by_group.total, by_group.items[0].category_name) == (1, "Ocio")

    untagged = MovementInput(
        account.id,
        MovementKind.EXPENSE,
        Decimal("100"),
        date(2026, 1, 5),
        category_id=category.id,
    )
    assert services.movements.update(movement.id, untagged).tags == ()
    assert services.movements.get(movement.id).tags == ()


def test_stored_rate_is_used_for_conversion(services) -> None:
    rate = services.rates.register_manual(
        CurrencyUnit.UF, Decimal("38000.123456"), date(2026, 1, 1)
    )
    assert services.rates.get_effective(CurrencyUnit.UF, date(2026, 2, 1)) == rate
