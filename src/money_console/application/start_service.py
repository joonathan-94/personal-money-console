from __future__ import annotations

from decimal import Decimal

from money_console.application.account_service import AccountInput
from money_console.application.category_service import add_base_categories
from money_console.application.dto import AccountDTO
from money_console.application.ports import UnitOfWorkFactory


class StartService:
    """Leaves an empty application ready to register movements."""

    def __init__(self, uow_factory: UnitOfWorkFactory) -> None:
        self._uow_factory = uow_factory

    def start(self, data: AccountInput, *, with_categories: bool) -> AccountDTO:
        """Create the first account and the suggested categories: everything or nothing."""
        account = data.to_entity()
        with self._uow_factory() as uow:
            saved = uow.accounts.save(account)
            if with_categories:
                add_base_categories(uow)
            uow.commit()
        return AccountDTO.from_entity(saved, Decimal(0))
