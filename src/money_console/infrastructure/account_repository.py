from __future__ import annotations

from collections.abc import Sequence
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from money_console.domain.account import Account
from money_console.domain.money import CurrencyUnit, Money
from money_console.infrastructure.audit import AuditAction, AuditEvent, record_audit_event
from money_console.infrastructure.models import Account as DBAccount


class AccountRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def save(self, account: Account, *, audit_action: AuditAction | None = None) -> Account:
        db_account = self._session.get(DBAccount, account.id) if account.id else None
        now = datetime.now(UTC)

        if db_account is None:
            db_account = DBAccount(
                uuid=account.uuid,
                name=account.name,
                account_type=account.account_type.value,
                nature=account.nature.value,
                currency=account.currency.value,
                initial_balance=account.initial_balance.amount,
                initial_balance_date=account.initial_balance_date,
                is_active=account.is_active,
                created_at=account.created_at,
                updated_at=now,
            )
            self._session.add(db_account)
            self._session.flush()
            account = Account(
                id=db_account.id,
                uuid=db_account.uuid,
                name=db_account.name,
                account_type=db_account.account_type,
                nature=db_account.nature,
                currency=db_account.currency,
                initial_balance=Money(
                    db_account.initial_balance, CurrencyUnit(db_account.currency)
                ),
                initial_balance_date=db_account.initial_balance_date,
                is_active=db_account.is_active,
                created_at=db_account.created_at,
                updated_at=db_account.updated_at,
            )
            record_audit_event(
                self._session,
                AuditEvent(
                    entity_type="Account",
                    entity_id=account.id,
                    entity_uuid=account.uuid,
                    action=audit_action or AuditAction.CREATE,
                    summary=f"Created account '{account.name}' ({account.currency.value}).",
                ),
            )
        else:
            db_account.name = account.name
            db_account.account_type = account.account_type.value
            db_account.nature = account.nature.value
            db_account.currency = account.currency.value
            db_account.initial_balance = account.initial_balance.amount
            db_account.initial_balance_date = account.initial_balance_date
            db_account.is_active = account.is_active
            db_account.updated_at = now
            self._session.flush()
            object.__setattr__(account, "updated_at", now)
            record_audit_event(
                self._session,
                AuditEvent(
                    entity_type="Account",
                    entity_id=account.id,
                    entity_uuid=account.uuid,
                    action=audit_action or AuditAction.UPDATE,
                    summary=f"Updated account '{account.name}'.",
                ),
            )
        return account

    def get_by_id(self, account_id: int) -> Account | None:
        db_account = self._session.get(DBAccount, account_id)
        return self._to_domain(db_account) if db_account else None

    def get_by_uuid(self, uuid: str) -> Account | None:
        stmt = select(DBAccount).where(DBAccount.uuid == uuid)
        db_account = self._session.scalar(stmt)
        return self._to_domain(db_account) if db_account else None

    def list_all(self, *, active_only: bool = False) -> Sequence[Account]:
        stmt = select(DBAccount).order_by(DBAccount.name)
        if active_only:
            stmt = stmt.where(DBAccount.is_active)
        db_accounts = self._session.scalars(stmt).all()
        return [self._to_domain(db) for db in db_accounts]

    @staticmethod
    def _to_domain(db: DBAccount) -> Account:
        currency = CurrencyUnit(db.currency)
        return Account(
            id=db.id,
            uuid=db.uuid,
            name=db.name,
            account_type=db.account_type,
            nature=db.nature,
            currency=currency,
            initial_balance=Money(db.initial_balance, currency),
            initial_balance_date=db.initial_balance_date,
            is_active=db.is_active,
            created_at=db.created_at,
            updated_at=db.updated_at,
        )
