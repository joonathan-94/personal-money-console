"""Reference checks shared by the use cases that write movements."""

from __future__ import annotations

from money_console.application.errors import NotFoundError, ValidationError
from money_console.application.ports import UnitOfWork
from money_console.domain.account import Account


def require_account(uow: UnitOfWork, account_id: int, *, current_id: int | None = None) -> Account:
    """Return the account, which must be active unless the record already uses it."""
    account = uow.accounts.get_by_id(account_id)
    if account is None:
        raise NotFoundError(f"La cuenta {account_id} no existe.")
    if not account.is_active and account.id != current_id:
        raise ValidationError(f"La cuenta '{account.name}' está inactiva. Elige otra.")
    return account


def require_category(uow: UnitOfWork, category_id: int, *, current_id: int | None = None) -> None:
    """Check the category, which must be active unless the record already uses it."""
    category = uow.categories.get_by_id(category_id)
    if category is None:
        raise NotFoundError(f"La categoría {category_id} no existe.")
    if not category.is_active and category.id != current_id:
        raise ValidationError(f"La categoría '{category.name}' está inactiva. Elige otra.")
