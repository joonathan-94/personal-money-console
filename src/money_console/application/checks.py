"""Checks shared by the use cases that write data.

They apply to what the user enters now. What is already stored, or comes in a backup, may
break them and must still be readable, so they do not belong to the entities.
"""

from __future__ import annotations

from datetime import date, timedelta

from money_console.application.errors import NotFoundError, ValidationError
from money_console.application.labels import format_date
from money_console.application.ports import UnitOfWork
from money_console.domain.account import Account
from money_console.domain.period import business_today

FIRST_DATE = date(1970, 1, 1)
MAX_DAYS_AHEAD = 366
MAX_TEXT_LENGTH = 500


def check_date(day: date) -> None:
    """Reject the years that can only be a typing mistake, such as 0026 or 2206."""
    if not FIRST_DATE <= day <= business_today() + timedelta(days=MAX_DAYS_AHEAD):
        raise ValidationError(f"La fecha {format_date(day)} no parece correcta. Revisa el año.")


def check_text(text: str | None) -> None:
    if text is not None and len(text) > MAX_TEXT_LENGTH:
        raise ValidationError(f"El texto admite hasta {MAX_TEXT_LENGTH} caracteres.")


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
