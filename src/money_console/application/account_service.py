from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import date
from decimal import Decimal

from money_console.application.card_service import review_cards
from money_console.application.checks import check_date
from money_console.application.dto import AccountDTO
from money_console.application.errors import ConflictError, NotFoundError
from money_console.application.ports import UnitOfWork, UnitOfWorkFactory
from money_console.domain.account import Account, AccountValidationError
from money_console.domain.credit_card import CardTerms
from money_console.domain.enums import AccountNature, AccountType, AuditAction, CurrencyUnit
from money_console.domain.money import Money
from money_console.domain.period import business_today


@dataclass(frozen=True, slots=True)
class AccountInput:
    """Editable account data.

    `initial_balance` is signed: debt on a liability account is negative.
    `nature` may be omitted except for accounts of type OTHER. `card` is optional even for
    a credit card: without it, the application only knows how much is owed.
    """

    name: str
    account_type: AccountType
    currency: CurrencyUnit
    initial_balance: Decimal
    initial_balance_date: date
    nature: AccountNature | None = None
    card: CardTerms | None = None

    def resolve_nature(self) -> AccountNature:
        if self.nature is not None:
            return self.nature
        if self.account_type is AccountType.OTHER:
            raise AccountValidationError("Indica si es dinero que tienes o dinero que debes.")
        if self.account_type is AccountType.CREDIT:
            return AccountNature.LIABILITY
        return AccountNature.ASSET

    def to_entity(self) -> Account:
        return Account(
            name=self.name,
            account_type=self.account_type,
            nature=self.resolve_nature(),
            currency=self.currency,
            initial_balance=Money(self.initial_balance, self.currency),
            initial_balance_date=self.initial_balance_date,
            card=self.card,
        )


class AccountService:
    def __init__(self, uow_factory: UnitOfWorkFactory) -> None:
        self._uow_factory = uow_factory

    def create(self, data: AccountInput) -> AccountDTO:
        check_date(data.initial_balance_date)
        account = data.to_entity()
        with self._uow_factory() as uow:
            saved = uow.accounts.save(account)
            uow.commit()
        return AccountDTO.from_entity(saved, Decimal(0))

    def update(self, account_id: int, data: AccountInput) -> AccountDTO:
        check_date(data.initial_balance_date)
        with self._uow_factory() as uow:
            current = self._get(uow, account_id)
            updated = replace(
                current,
                name=data.name,
                account_type=data.account_type,
                nature=data.resolve_nature(),
                currency=data.currency,
                initial_balance=Money(data.initial_balance, data.currency),
                initial_balance_date=data.initial_balance_date,
                card=data.card,
            )
            changes_meaning = (updated.currency, updated.nature) != (
                current.currency,
                current.nature,
            )
            if changes_meaning and uow.goals.exists_for_account(account_id):
                raise ConflictError(
                    "Una cuenta asociada a una meta de ahorro no puede cambiar de moneda ni pasar "
                    "de dinero que tienes a dinero que debes."
                )
            if changes_meaning and uow.recurring.exists_for_account(account_id):
                raise ConflictError(
                    "Una cuenta con recurrentes no puede cambiar de moneda ni pasar de dinero que "
                    "tienes a dinero que debes. Cambia antes la cuenta en Recurrentes."
                )
            if changes_meaning and uow.movements.exists_for_account(account_id):
                raise ConflictError(
                    "Una cuenta con movimientos no puede cambiar de moneda ni pasar de dinero que "
                    "tienes a dinero que debes, o al revés. "
                    "Crea una cuenta nueva si lo necesitas."
                )
            return self._save(uow, updated)

    def deactivate(self, account_id: int) -> AccountDTO:
        return self._set_active(account_id, active=False)

    def reactivate(self, account_id: int) -> AccountDTO:
        return self._set_active(account_id, active=True)

    def get(self, account_id: int) -> AccountDTO:
        with self._uow_factory() as uow:
            return self._to_dto(uow, self._get(uow, account_id))

    def list_all(self, *, active_only: bool = False) -> tuple[AccountDTO, ...]:
        with self._uow_factory() as uow:
            totals = uow.movements.net_totals_by_account()
            accounts = uow.accounts.list_all(active_only=active_only)
            cards = review_cards(uow, accounts, totals, business_today())
            return tuple(
                AccountDTO.from_entity(
                    account, totals.get(account.id, Decimal(0)), cards.get(account.id)
                )
                for account in accounts
            )

    def _set_active(self, account_id: int, *, active: bool) -> AccountDTO:
        with self._uow_factory() as uow:
            account = self._get(uow, account_id)
            if account.is_active is active:
                return self._to_dto(uow, account)
            if active:
                account.activate()
            else:
                account.deactivate()
            action = AuditAction.RESTORE if active else AuditAction.DEACTIVATE
            return self._save(uow, account, action)

    def _save(
        self, uow: UnitOfWork, account: Account, action: AuditAction | None = None
    ) -> AccountDTO:
        result = self._to_dto(uow, uow.accounts.save(account, audit_action=action))
        uow.commit()
        return result

    @staticmethod
    def _get(uow: UnitOfWork, account_id: int) -> Account:
        account = uow.accounts.get_by_id(account_id)
        if account is None:
            raise NotFoundError(f"La cuenta {account_id} no existe.")
        return account

    @staticmethod
    def _to_dto(uow: UnitOfWork, account: Account) -> AccountDTO:
        totals = uow.movements.net_totals_by_account()
        return AccountDTO.from_entity(account, totals.get(account.id, Decimal(0)))
