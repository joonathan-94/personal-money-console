from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy.orm import Session

from money_console.application.ports import MovementFilter
from money_console.domain.account import Account
from money_console.domain.balance_calculator import BalanceCalculator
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
from money_console.infrastructure.account_repository import AccountRepository
from money_console.infrastructure.category_repository import CategoryRepository
from money_console.infrastructure.movement_repository import MovementRepository


@pytest.mark.integration
def test_movement_repository_crud_and_soft_delete(db_session: Session) -> None:
    acc_repo = AccountRepository(db_session)
    cat_repo = CategoryRepository(db_session)
    mov_repo = MovementRepository(db_session)

    account = acc_repo.save(
        Account(
            name="Cuenta Sueldo",
            account_type=AccountType.CHECKING,
            nature=AccountNature.ASSET,
            currency=CurrencyUnit.CLP,
            initial_balance=Money(Decimal("200000"), CurrencyUnit.CLP),
            initial_balance_date=date(2026, 1, 1),
        )
    )
    category = cat_repo.save(Category(name="Supermercado", kakeibo_group=KakeiboGroup.SURVIVAL))

    # 1. Income movement
    mov_income = mov_repo.save(
        Movement(
            account_id=account.id,
            kind=MovementKind.INCOME,
            direction=MovementDirection.INFLOW,
            amount=Money(Decimal("100000"), CurrencyUnit.CLP),
            occurred_on=date(2026, 1, 5),
            description="Bono",
        )
    )
    assert mov_income.id is not None

    # 2. Expense movement
    mov_expense = mov_repo.save(
        Movement(
            account_id=account.id,
            kind=MovementKind.EXPENSE,
            direction=MovementDirection.OUTFLOW,
            amount=Money(Decimal("50000"), CurrencyUnit.CLP),
            occurred_on=date(2026, 1, 10),
            category_id=category.id,
            description="Compras semana",
        )
    )
    assert mov_expense.id is not None

    # Verify list
    movements = mov_repo.search(MovementFilter(account_id=account.id))
    assert len(movements) == 2

    # Calculate balance
    balance = BalanceCalculator.calculate_balance(account, movements)
    # 200,000 + 100,000 - 50,000 = 250,000
    assert balance == Money(Decimal("250000"), CurrencyUnit.CLP)

    # Soft delete
    mov_expense.soft_delete()
    mov_repo.save(mov_expense)

    active_movements = mov_repo.search(MovementFilter(account_id=account.id, include_deleted=False))
    assert len(active_movements) == 1

    all_movements = mov_repo.search(MovementFilter(account_id=account.id, include_deleted=True))
    assert len(all_movements) == 2

    new_balance = BalanceCalculator.calculate_balance(account, all_movements)
    # 200,000 + 100,000 = 300,000
    assert new_balance == Money(Decimal("300000"), CurrencyUnit.CLP)

    # Restore movement and test combinable search filters
    mov_expense.restore()
    mov_repo.save(mov_expense)

    filtered_kakeibo = mov_repo.search(
        MovementFilter(
            kakeibo_group=KakeiboGroup.SURVIVAL,
            search_text="semana",
            min_amount=Decimal("40000"),
            max_amount=Decimal("60000"),
        )
    )
    assert len(filtered_kakeibo) == 1
    assert filtered_kakeibo[0].id == mov_expense.id

    filtered_income = mov_repo.search(
        MovementFilter(kind=MovementKind.INCOME, start_date=date(2026, 1, 1))
    )
    assert len(filtered_income) == 1
    assert filtered_income[0].id == mov_income.id
