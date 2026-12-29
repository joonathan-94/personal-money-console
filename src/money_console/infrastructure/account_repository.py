from __future__ import annotations

from collections.abc import Sequence
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from money_console.domain.account import Account
from money_console.domain.credit_card import CardTerms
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
                **_card_values(account),
                is_active=account.is_active,
                created_at=account.created_at,
                updated_at=now,
            )
            self._session.add(db_account)
            self._session.flush()
            account = self._to_domain(db_account)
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
            for name, value in _card_values(account).items():
                setattr(db_account, name, value)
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
            card=_read_card(db),
            is_active=db.is_active,
            created_at=db.created_at,
            updated_at=db.updated_at,
        )


def _card_values(account: Account) -> dict[str, object]:
    card = account.card
    limit = card.credit_limit if card else None
    return {
        "closing_day": card.closing_day if card else None,
        "due_day": card.due_day if card else None,
        "credit_limit": limit.amount if limit else None,
        "minimum_percent": card.minimum_percent if card else None,
    }


def _read_card(db: DBAccount) -> CardTerms | None:
    if db.closing_day is None or db.due_day is None:
        return None
    limit = db.credit_limit
    return CardTerms(
        closing_day=db.closing_day,
        due_day=db.due_day,
        credit_limit=None if limit is None else Money(limit, CurrencyUnit(db.currency)),
        minimum_percent=db.minimum_percent,
    )
