from __future__ import annotations

from collections.abc import Collection
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from money_console.domain.enums import AuditAction, CurrencyUnit
from money_console.domain.money import Money
from money_console.domain.transfer import Transfer
from money_console.infrastructure.audit import AuditEvent, record_audit_event
from money_console.infrastructure.models import Transfer as DBTransfer


class TransferRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def save(self, transfer: Transfer, *, audit_action: AuditAction | None = None) -> Transfer:
        db_transfer = self._session.get(DBTransfer, transfer.id) if transfer.id else None
        if db_transfer is None:
            db_transfer = DBTransfer(uuid=transfer.uuid, created_at=transfer.created_at)
            self._session.add(db_transfer)
            action = AuditAction.CREATE
        elif db_transfer.deleted_at is None and transfer.deleted_at is not None:
            action = AuditAction.SOFT_DELETE
        elif db_transfer.deleted_at is not None and transfer.deleted_at is None:
            action = AuditAction.RESTORE
        else:
            action = AuditAction.UPDATE

        db_transfer.from_account_id = transfer.from_account_id
        db_transfer.to_account_id = transfer.to_account_id
        db_transfer.occurred_on = transfer.occurred_on
        db_transfer.source_amount = transfer.source_amount.amount
        db_transfer.source_currency = transfer.source_amount.unit.value
        db_transfer.destination_amount = transfer.destination_amount.amount
        db_transfer.destination_currency = transfer.destination_amount.unit.value
        db_transfer.exchange_rate_id = transfer.exchange_rate_id
        db_transfer.description = transfer.description
        db_transfer.updated_at = datetime.now(UTC)
        db_transfer.deleted_at = transfer.deleted_at
        self._session.flush()

        saved = self._to_domain(db_transfer)
        action = audit_action or action
        record_audit_event(
            self._session,
            AuditEvent(
                entity_type="Transfer",
                entity_id=saved.id,
                entity_uuid=saved.uuid,
                action=action,
                summary=(
                    f"{action.value} transfer of {saved.source_amount} from account "
                    f"{saved.from_account_id} to account {saved.to_account_id}."
                ),
            ),
        )
        return saved

    def get_by_id(self, transfer_id: int) -> Transfer | None:
        db_transfer = self._session.get(DBTransfer, transfer_id)
        return self._to_domain(db_transfer) if db_transfer else None

    def get_many(self, transfer_ids: Collection[int]) -> dict[int, Transfer]:
        if not transfer_ids:
            return {}
        stmt = select(DBTransfer).where(DBTransfer.id.in_(transfer_ids))
        return {db.id: self._to_domain(db) for db in self._session.scalars(stmt)}

    @staticmethod
    def _to_domain(db: DBTransfer) -> Transfer:
        return Transfer(
            id=db.id,
            uuid=db.uuid,
            from_account_id=db.from_account_id,
            to_account_id=db.to_account_id,
            source_amount=Money(db.source_amount, CurrencyUnit(db.source_currency)),
            destination_amount=Money(db.destination_amount, CurrencyUnit(db.destination_currency)),
            occurred_on=db.occurred_on,
            exchange_rate_id=db.exchange_rate_id,
            description=db.description,
            created_at=db.created_at,
            updated_at=db.updated_at,
            deleted_at=db.deleted_at,
        )
