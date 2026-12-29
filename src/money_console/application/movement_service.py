from __future__ import annotations

from collections.abc import Collection, Sequence
from dataclasses import dataclass, replace
from datetime import date, timedelta
from decimal import Decimal

from money_console.application.checks import (
    check_date,
    check_text,
    require_account,
    require_category,
)
from money_console.application.doubts import ask_about
from money_console.application.dto import (
    AccountOptionDTO,
    CatalogDTO,
    CategoryDTO,
    MovementDTO,
    MovementPage,
    TagDTO,
)
from money_console.application.errors import ConflictError, NotFoundError, ValidationError
from money_console.application.goal_allocations import save_movement
from money_console.application.ports import MovementFilter, UnitOfWork, UnitOfWorkFactory
from money_console.domain.account import Account
from money_console.domain.enums import (
    AccountNature,
    AccountType,
    MovementDirection,
    MovementKind,
)
from money_console.domain.habits import Habits
from money_console.domain.money import Money
from money_console.domain.movement import Movement
from money_console.domain.period import business_today

DEFAULT_PAGE_SIZE = 100
# Two years remember what is paid once a year, and the limit keeps the form fast.
HABIT_DAYS = 730
MAX_REMEMBERED = 5000

_FIXED_DIRECTIONS = {
    MovementKind.INCOME: MovementDirection.INFLOW,
    MovementKind.EXPENSE: MovementDirection.OUTFLOW,
}


@dataclass(frozen=True, slots=True)
class MovementInput:
    """Editable movement data. The amount is expressed in the account currency.

    `direction` is only needed for adjustments; income and expenses imply it.
    """

    account_id: int
    kind: MovementKind
    amount: Decimal
    occurred_on: date
    description: str | None = None
    category_id: int | None = None
    direction: MovementDirection | None = None
    exchange_rate_id: int | None = None
    tag_ids: frozenset[int] = frozenset()
    installments: int | None = None

    def resolve_direction(self) -> MovementDirection:
        if self.kind not in (*_FIXED_DIRECTIONS, MovementKind.ADJUSTMENT):
            raise ValidationError(
                "Las transferencias no se registran como movimientos independientes."
            )
        direction = self.direction or _FIXED_DIRECTIONS.get(self.kind)
        if direction is None:
            raise ValidationError("Indica si el ajuste aumenta o disminuye el saldo.")
        return direction


class MovementService:
    def __init__(self, uow_factory: UnitOfWorkFactory) -> None:
        self._uow_factory = uow_factory

    def create(self, data: MovementInput, *, ask: bool = False) -> MovementDTO:
        """Register a movement.

        With `ask`, what looks like a mistake raises NeedsConfirmationError and is not saved.
        """
        with self._uow_factory() as uow:
            movement = self.add(uow, data)
            if ask:
                ask_about(uow, movement, may_be_pending=True)
            result = self._to_dto(uow, movement)
            uow.commit()
            return result

    @classmethod
    def add(cls, uow: UnitOfWork, data: MovementInput) -> Movement:
        """Check and store a movement as part of a transaction that the caller commits."""
        direction = data.resolve_direction()
        account = cls._check_references(uow, data)
        movement = Movement(
            account_id=data.account_id,
            kind=data.kind,
            direction=direction,
            amount=Money(data.amount, account.currency),
            occurred_on=data.occurred_on,
            description=data.description,
            category_id=data.category_id,
            exchange_rate_id=data.exchange_rate_id,
            installments=data.installments,
        )
        return save_movement(uow, movement, data.tag_ids)

    def update(self, movement_id: int, data: MovementInput, *, ask: bool = False) -> MovementDTO:
        """Edit a movement; `ask` works as in create().

        References that do not change may be inactive, so history stays editable;
        newly assigned accounts, categories and tags must be active.
        """
        direction = data.resolve_direction()
        with self._uow_factory() as uow:
            current = self._get_independent(uow, movement_id)
            if current.is_deleted:
                raise ConflictError("Restaura el movimiento antes de editarlo.")
            account = self._check_references(uow, data, current)
            movement = replace(
                current,
                account_id=data.account_id,
                kind=data.kind,
                direction=direction,
                amount=Money(data.amount, account.currency),
                occurred_on=data.occurred_on,
                description=data.description,
                category_id=data.category_id,
                exchange_rate_id=data.exchange_rate_id,
                installments=data.installments,
            )
            saved = save_movement(uow, movement, data.tag_ids)
            if ask and _what_is_compared(saved) != _what_is_compared(current):
                ask_about(uow, saved)
            result = self._to_dto(uow, saved)
            uow.commit()
            return result

    def delete(self, movement_id: int) -> None:
        with self._uow_factory() as uow:
            movement = self._get_independent(uow, movement_id)
            if movement.is_deleted:
                return
            movement.soft_delete()
            save_movement(uow, movement)
            uow.commit()

    def restore(self, movement_id: int) -> MovementDTO:
        with self._uow_factory() as uow:
            movement = self._get_independent(uow, movement_id)
            if movement.is_deleted:
                movement.restore()
                movement = save_movement(uow, movement)
                uow.commit()
            return self._to_dto(uow, movement)

    def get(self, movement_id: int) -> MovementDTO:
        with self._uow_factory() as uow:
            return self._to_dto(uow, self._get(uow, movement_id))

    def search(
        self,
        criteria: MovementFilter | None = None,
        *,
        limit: int = DEFAULT_PAGE_SIZE,
        offset: int = 0,
    ) -> MovementPage:
        if limit < 1 or offset < 0:
            raise ValidationError("La página solicitada no es válida.")
        criteria = criteria or MovementFilter()
        with self._uow_factory() as uow:
            catalog = self._load_catalog(uow)
            if offset:
                total = uow.movements.count(criteria)
                movements = uow.movements.search(criteria, limit=limit, offset=offset, total=total)
            else:
                movements = uow.movements.search(criteria, limit=limit)
                # Everything fits in one page: there is nothing else to count.
                is_complete = len(movements) < limit
                total = len(movements) if is_complete else uow.movements.count(criteria)
            return MovementPage(self._to_dtos(uow, movements, catalog), total, catalog)

    def get_catalog(self) -> CatalogDTO:
        with self._uow_factory() as uow:
            return self._load_catalog(uow)

    def get_habits(
        self, kind: MovementKind, *, accounts: Collection[int], categories: Collection[int]
    ) -> Habits:
        """Return what usually goes with each description.

        `accounts` and `categories` are the ones that a new movement can use.
        """
        today = business_today()
        lately = MovementFilter(kind=kind, start_date=today - timedelta(days=HABIT_DAYS))
        with self._uow_factory() as uow:
            past = uow.movements.list_past(lately, limit=MAX_REMEMBERED, described=True)
        return Habits(past, today, accounts=accounts, categories=categories)

    @staticmethod
    def _get(uow: UnitOfWork, movement_id: int) -> Movement:
        movement = uow.movements.get_by_id(movement_id)
        if movement is None:
            raise NotFoundError(f"El movimiento {movement_id} no existe.")
        return movement

    def _get_independent(self, uow: UnitOfWork, movement_id: int) -> Movement:
        movement = self._get(uow, movement_id)
        if movement.transfer_id is not None or movement.linked_transfer_id is not None:
            raise ConflictError(
                "Este movimiento pertenece a una transferencia: modifica la transferencia completa."
            )
        return movement

    @staticmethod
    def _check_references(
        uow: UnitOfWork, data: MovementInput, current: Movement | None = None
    ) -> Account:
        check_date(data.occurred_on)
        check_text(data.description)
        account = require_account(
            uow, data.account_id, current_id=current.account_id if current else None
        )
        if data.kind is MovementKind.INCOME and account.nature is not AccountNature.ASSET:
            raise ValidationError(
                "Los ingresos solo se registran en cuentas con dinero tuyo, no en deudas."
            )

        if data.installments is not None and account.account_type is not AccountType.CREDIT:
            raise ValidationError("Las cuotas solo se usan en compras con tarjeta de crédito.")

        if data.category_id is not None:
            require_category(
                uow, data.category_id, current_id=current.category_id if current else None
            )

        if data.exchange_rate_id is not None and uow.rates.get_by_id(data.exchange_rate_id) is None:
            raise NotFoundError(f"La tasa {data.exchange_rate_id} no existe.")

        kept_tags: frozenset[int] = frozenset()
        if current is not None:
            kept_tags = uow.movements.tag_ids_by_movement([current.id]).get(current.id, kept_tags)
        for tag_id in data.tag_ids - kept_tags:
            tag = uow.tags.get_by_id(tag_id)
            if tag is None:
                raise NotFoundError(f"La etiqueta {tag_id} no existe.")
            if not tag.is_active:
                raise ValidationError(f"La etiqueta '{tag.name}' está inactiva. Quítala.")
        return account

    def _to_dto(self, uow: UnitOfWork, movement: Movement) -> MovementDTO:
        return self._to_dtos(uow, [movement], self._load_catalog(uow))[0]

    @staticmethod
    def _load_catalog(uow: UnitOfWork) -> CatalogDTO:
        return CatalogDTO(
            accounts=tuple(map(AccountOptionDTO.from_entity, uow.accounts.list_all())),
            categories=tuple(map(CategoryDTO.from_entity, uow.categories.list_all())),
            tags=tuple(map(TagDTO.from_entity, uow.tags.list_all())),
        )

    @staticmethod
    def _to_dtos(
        uow: UnitOfWork, movements: Sequence[Movement], catalog: CatalogDTO
    ) -> tuple[MovementDTO, ...]:
        if not movements:
            return ()
        accounts = {account.id: account for account in catalog.accounts}
        categories = {category.id: category for category in catalog.categories}
        tags = {tag.id: tag for tag in catalog.tags}
        tag_ids = uow.movements.tag_ids_by_movement([movement.id for movement in movements])
        transfers = uow.transfers.get_many(
            {movement.transfer_id for movement in movements if movement.transfer_id is not None}
        )

        result = []
        for movement in movements:
            category = categories.get(movement.category_id)
            counterpart = None
            if movement.transfer_id is not None:
                transfer = transfers[movement.transfer_id]
                counterpart = accounts[
                    transfer.to_account_id
                    if movement.kind is MovementKind.TRANSFER_OUT
                    else transfer.from_account_id
                ].name
            movement_tags = (tags[tag_id] for tag_id in tag_ids.get(movement.id, ()))
            result.append(
                MovementDTO(
                    id=movement.id,
                    account_id=movement.account_id,
                    account_name=accounts[movement.account_id].name,
                    kind=movement.kind,
                    direction=movement.direction,
                    amount=movement.amount,
                    occurred_on=movement.occurred_on,
                    description=movement.description,
                    category_id=movement.category_id,
                    category_name=category.name if category else None,
                    kakeibo_group=category.kakeibo_group if category else None,
                    tags=tuple(sorted(movement_tags, key=lambda tag: tag.name)),
                    exchange_rate_id=movement.exchange_rate_id,
                    installments=movement.installments,
                    is_deleted=movement.is_deleted,
                    transfer_id=movement.transfer_id or movement.linked_transfer_id,
                    is_transfer_fee=movement.linked_transfer_id is not None,
                    counterpart_account_name=counterpart,
                )
            )
        return tuple(result)


def _what_is_compared(movement: Movement) -> tuple[object, ...]:
    """Return what can make a movement look like a mistake."""
    return (
        movement.amount,
        movement.occurred_on,
        movement.description,
        movement.category_id,
        movement.account_id,
    )
