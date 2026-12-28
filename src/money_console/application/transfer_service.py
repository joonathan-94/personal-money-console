from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import date
from decimal import Decimal

from money_console.application.checks import (
    check_date,
    check_text,
    require_account,
    require_category,
)
from money_console.application.dto import TransferDTO, TransferQuote
from money_console.application.errors import ConflictError, NotFoundError, ValidationError
from money_console.application.goal_allocations import save_movement
from money_console.application.ports import UnitOfWork, UnitOfWorkFactory
from money_console.domain.account import Account
from money_console.domain.conversion_service import CurrencyConversionService
from money_console.domain.enums import CurrencyUnit, MovementKind
from money_console.domain.exchange_rate import ExchangeRate
from money_console.domain.money import Money
from money_console.domain.movement import Movement
from money_console.domain.rate_snapshot import RateSnapshot
from money_console.domain.transfer import Transfer


@dataclass(frozen=True, slots=True)
class TransferInput:
    """Editable transfer data.

    `amount` and `fee_amount` are in the source account currency. `received_amount` only
    applies between currencies: leave it empty to calculate it with the rate in force, or
    set what actually arrived when the bank applied its own rate.
    """

    from_account_id: int
    to_account_id: int
    amount: Decimal
    occurred_on: date
    description: str | None = None
    received_amount: Decimal | None = None
    fee_amount: Decimal | None = None
    fee_category_id: int | None = None

    def check(self) -> None:
        check_date(self.occurred_on)
        check_text(self.description)


def check_convertible(source: CurrencyUnit, destination: CurrencyUnit) -> None:
    if source is not destination and CurrencyUnit.CLP not in (source, destination):
        raise ValidationError(
            "No hay conversión directa entre USD y UF. "
            "Haz dos transferencias pasando por una cuenta en CLP."
        )


@dataclass(slots=True)
class _TransferMovements:
    outgoing: Movement
    incoming: Movement
    fees: list[Movement]

    @property
    def active_fee(self) -> Movement | None:
        return next((fee for fee in self.fees if not fee.is_deleted), None)

    def fee_of(self, transfer: Transfer) -> Movement | None:
        """Return the fee in force, or the one removed together with a deleted transfer.

        Both share the deletion time, unlike fees removed earlier while editing. The newest
        one wins because the system clock may give two consecutive changes the same time.
        """
        matches = [fee for fee in self.fees if fee.deleted_at == transfer.deleted_at]
        return max(matches, key=lambda fee: fee.id, default=None)


class TransferService:
    def __init__(self, uow_factory: UnitOfWorkFactory) -> None:
        self._uow_factory = uow_factory

    def create(self, data: TransferInput) -> TransferDTO:
        with self._uow_factory() as uow:
            return self._commit(uow, self.add(uow, data))

    @classmethod
    def add(cls, uow: UnitOfWork, data: TransferInput) -> Transfer:
        """Check and store a transfer as part of a transaction that the caller commits."""
        data.check()
        source = require_account(uow, data.from_account_id)
        destination = require_account(uow, data.to_account_id)
        rate = cls._find_rate(uow, source, destination, data.occurred_on)
        sent = Money(data.amount, source.currency)
        transfer = uow.transfers.save(
            Transfer(
                from_account_id=source.id,
                to_account_id=destination.id,
                source_amount=sent,
                destination_amount=cls._received(data, sent, destination, rate),
                occurred_on=data.occurred_on,
                exchange_rate_id=rate.id if rate else None,
                description=data.description,
            )
        )
        save_movement(uow, transfer.build_outgoing_leg())
        save_movement(uow, transfer.build_incoming_leg())
        cls._save_fee(uow, transfer, data, None)
        return transfer

    def update(self, transfer_id: int, data: TransferInput) -> TransferDTO:
        data.check()
        with self._uow_factory() as uow:
            current = self._get(uow, transfer_id)
            if current.is_deleted:
                raise ConflictError("Restaura la transferencia antes de editarla.")
            movements = self._get_movements(uow, transfer_id)
            source = require_account(uow, data.from_account_id, current_id=current.from_account_id)
            destination = require_account(uow, data.to_account_id, current_id=current.to_account_id)
            rate = self._find_rate(uow, source, destination, data.occurred_on, current)
            sent = Money(data.amount, source.currency)
            transfer = uow.transfers.save(
                replace(
                    current,
                    from_account_id=source.id,
                    to_account_id=destination.id,
                    source_amount=sent,
                    destination_amount=self._received(data, sent, destination, rate),
                    occurred_on=data.occurred_on,
                    exchange_rate_id=rate.id if rate else None,
                    description=data.description,
                )
            )
            save_movement(uow, transfer.build_outgoing_leg(movements.outgoing))
            save_movement(uow, transfer.build_incoming_leg(movements.incoming))
            self._save_fee(uow, transfer, data, movements.active_fee)
            return self._commit(uow, transfer)

    def delete(self, transfer_id: int) -> None:
        """Delete the transfer together with its legs and fee."""
        with self._uow_factory() as uow:
            transfer = self._get(uow, transfer_id)
            if transfer.is_deleted:
                return
            fee = self._get_movements(uow, transfer_id).active_fee
            transfer.soft_delete()
            self._save_deletion_state(uow, transfer, fee)
            uow.commit()

    def restore(self, transfer_id: int) -> TransferDTO:
        """Restore the transfer, its legs and the fee deleted along with it."""
        with self._uow_factory() as uow:
            transfer = self._get(uow, transfer_id)
            if not transfer.is_deleted:
                raise ConflictError(
                    "La transferencia está vigente. Edítala si quieres agregar una comisión."
                )
            fee = self._get_movements(uow, transfer_id).fee_of(transfer)
            transfer.restore()
            self._save_deletion_state(uow, transfer, fee)
            return self._commit(uow, transfer)

    def get(self, transfer_id: int) -> TransferDTO:
        with self._uow_factory() as uow:
            return self._to_dto(uow, self._get(uow, transfer_id))

    def quote(
        self,
        from_account_id: int,
        to_account_id: int,
        amount: Decimal,
        on_date: date,
        *,
        transfer_id: int | None = None,
    ) -> TransferQuote:
        """Calculate what would arrive, without storing anything."""
        with self._uow_factory() as uow:
            current = self._get(uow, transfer_id) if transfer_id is not None else None
            source = require_account(
                uow, from_account_id, current_id=current.from_account_id if current else None
            )
            destination = require_account(
                uow, to_account_id, current_id=current.to_account_id if current else None
            )
            rate = self._find_rate(uow, source, destination, on_date, current)
        sent = Money(amount, source.currency)
        return TransferQuote(
            received=self._convert(sent, destination.currency, rate),
            rate=RateSnapshot.from_rate(rate) if rate else None,
        )

    @staticmethod
    def _find_rate(
        uow: UnitOfWork,
        source: Account,
        destination: Account,
        on_date: date,
        current: Transfer | None = None,
    ) -> ExchangeRate | None:
        """Return the rate to apply, or None within the same currency.

        An existing transfer keeps its rate unless its date or currencies change, so rates
        registered later never rewrite history.
        """
        units = (source.currency, destination.currency)
        check_convertible(*units)
        if units[0] is units[1]:
            return None
        if (
            current is not None
            and current.exchange_rate_id is not None
            and current.occurred_on == on_date
            and (current.source_amount.unit, current.destination_amount.unit) == units
        ):
            return uow.rates.get_by_id(current.exchange_rate_id)
        rate_type = units[1] if units[0] is CurrencyUnit.CLP else units[0]
        rate = uow.rates.get_effective_rate(rate_type, on_date)
        if rate is None:
            raise NotFoundError(
                f"No hay una tasa {rate_type.value} vigente al {on_date:%d-%m-%Y}. "
                "Regístrala en la sección Tasas."
            )
        return rate

    @staticmethod
    def _convert(amount: Money, target: CurrencyUnit, rate: ExchangeRate | None) -> Money:
        return CurrencyConversionService.convert(amount, target, rate) if rate else amount

    @classmethod
    def _received(
        cls, data: TransferInput, sent: Money, destination: Account, rate: ExchangeRate | None
    ) -> Money:
        if data.received_amount is not None:
            return Money(data.received_amount, destination.currency)
        return cls._convert(sent, destination.currency, rate)

    @staticmethod
    def _save_fee(
        uow: UnitOfWork, transfer: Transfer, data: TransferInput, current: Movement | None
    ) -> None:
        if data.fee_amount is None:
            if current is not None:
                current.soft_delete()
                save_movement(uow, current)
            return
        if data.fee_category_id is None:
            raise ValidationError("Selecciona una categoría para la comisión.")
        require_category(
            uow, data.fee_category_id, current_id=current.category_id if current else None
        )
        amount = Money(data.fee_amount, transfer.source_amount.unit)
        save_movement(uow, transfer.build_fee(amount, data.fee_category_id, current))

    def _save_deletion_state(
        self, uow: UnitOfWork, transfer: Transfer, fee: Movement | None
    ) -> None:
        """Give the legs and the fee the same deletion state as the transfer."""
        movements = self._get_movements(uow, transfer.id)
        uow.transfers.save(transfer)
        save_movement(uow, transfer.build_outgoing_leg(movements.outgoing))
        save_movement(uow, transfer.build_incoming_leg(movements.incoming))
        if fee is not None:
            save_movement(uow, transfer.build_fee(fee.amount, fee.category_id, fee))

    def _commit(self, uow: UnitOfWork, transfer: Transfer) -> TransferDTO:
        result = self._to_dto(uow, transfer)
        uow.commit()
        return result

    @staticmethod
    def _get(uow: UnitOfWork, transfer_id: int) -> Transfer:
        transfer = uow.transfers.get_by_id(transfer_id)
        if transfer is None:
            raise NotFoundError(f"La transferencia {transfer_id} no existe.")
        return transfer

    @staticmethod
    def _get_movements(uow: UnitOfWork, transfer_id: int) -> _TransferMovements:
        found = uow.movements.list_by_transfer(transfer_id)
        by_kind = {m.kind: m for m in found if m.kind is not MovementKind.EXPENSE}
        try:
            return _TransferMovements(
                outgoing=by_kind[MovementKind.TRANSFER_OUT],
                incoming=by_kind[MovementKind.TRANSFER_IN],
                fees=[m for m in found if m.kind is MovementKind.EXPENSE],
            )
        except KeyError as exc:
            raise ConflictError(
                f"La transferencia {transfer_id} está incompleta: le falta uno de sus movimientos."
            ) from exc

    def _to_dto(self, uow: UnitOfWork, transfer: Transfer) -> TransferDTO:
        source = uow.accounts.get_by_id(transfer.from_account_id)
        destination = uow.accounts.get_by_id(transfer.to_account_id)
        fee = self._get_movements(uow, transfer.id).fee_of(transfer)
        rate = (
            uow.rates.get_by_id(transfer.exchange_rate_id)
            if transfer.exchange_rate_id is not None
            else None
        )
        calculated = self._convert(transfer.source_amount, transfer.destination_amount.unit, rate)
        return TransferDTO(
            id=transfer.id,
            from_account_id=source.id,
            from_account_name=source.name,
            to_account_id=destination.id,
            to_account_name=destination.name,
            source_amount=transfer.source_amount,
            destination_amount=transfer.destination_amount,
            occurred_on=transfer.occurred_on,
            description=transfer.description,
            rate=RateSnapshot.from_rate(rate) if rate else None,
            is_received_calculated=calculated == transfer.destination_amount,
            fee_amount=fee.amount if fee else None,
            fee_category_id=fee.category_id if fee else None,
            is_deleted=transfer.is_deleted,
        )
