from __future__ import annotations

from collections.abc import Collection, Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import date, timedelta
from decimal import Decimal
from heapq import merge

from money_console.application.card_service import card_payments, review_cards
from money_console.application.checks import check_date, require_account, require_category
from money_console.application.doubts import ask_about
from money_console.application.dto import (
    RecurringDTO,
    RecurringPageDTO,
    RecurringRecordDTO,
    UpcomingDTO,
)
from money_console.application.errors import ConflictError, NotFoundError, ValidationError
from money_console.application.movement_service import MovementInput, MovementService
from money_console.application.ports import UnitOfWork, UnitOfWorkFactory
from money_console.application.transfer_service import (
    TransferInput,
    TransferService,
    check_convertible,
)
from money_console.domain.account import Account
from money_console.domain.category import Category
from money_console.domain.credit_card import CardStatus
from money_console.domain.enums import (
    AccountNature,
    AuditAction,
    Frequency,
    MovementKind,
    RecurringKind,
    ResolutionStatus,
)
from money_console.domain.money import Money
from money_console.domain.period import business_today
from money_console.domain.recurring import MAX_DAYS_LATE, RecurringItem, ResolvedDate

DAYS_AHEAD = 30


@dataclass(frozen=True, slots=True)
class RecurringInput:
    """Editable data of something that repeats, in the currency of its (source) account.

    `next_on` is the next date to propose. The ones that follow keep its weekday or its day
    of the month.
    """

    name: str
    kind: RecurringKind
    amount: Decimal
    account_id: int
    frequency: Frequency
    next_on: date
    ends_on: date | None = None
    to_account_id: int | None = None
    category_id: int | None = None


@dataclass(frozen=True, slots=True)
class ConfirmInput:
    """What really happened, which may differ from what was expected."""

    amount: Decimal
    occurred_on: date


class RecurringService:
    """Proposes what repeats. Nothing is registered until the user confirms a date."""

    def __init__(self, uow_factory: UnitOfWorkFactory) -> None:
        self._uow_factory = uow_factory

    def create(self, data: RecurringInput) -> int:
        with self._uow_factory() as uow:
            _check_first_date(data.next_on)
            account = _check_references(uow, data)
            item = RecurringItem(
                name=data.name,
                kind=data.kind,
                amount=Money(data.amount, account.currency),
                account_id=account.id,
                to_account_id=data.to_account_id,
                category_id=data.category_id,
                frequency=data.frequency,
                starts_on=data.next_on,
                ends_on=data.ends_on,
            )
            return self._save(uow, item)

    def update(self, item_id: int, data: RecurringInput) -> int:
        """Change what is proposed from now on; what was registered stays the same.

        Accounts and categories that do not change may be inactive.
        """
        with self._uow_factory() as uow:
            current = _get(uow, item_id)
            account = _check_references(uow, data, current)
            schedule = (current.starts_on, current.resumed_on)
            today = business_today()
            shown = current.next_date(today, read_answers(uow, [current], today).get(item_id, ()))
            if (data.next_on, data.frequency) != (shown, current.frequency):
                # Only then: the first date remembers the 31st when the next one is a 28th.
                _check_first_date(data.next_on)
                schedule = (data.next_on, None)
            item = replace(
                current,
                name=data.name,
                kind=data.kind,
                amount=Money(data.amount, account.currency),
                account_id=account.id,
                to_account_id=data.to_account_id,
                category_id=data.category_id,
                frequency=data.frequency,
                starts_on=schedule[0],
                resumed_on=schedule[1],
                ends_on=data.ends_on,
            )
            return self._save(uow, item)

    def pause(self, item_id: int) -> None:
        with self._uow_factory() as uow:
            item = _get(uow, item_id)
            if item.is_active:
                item.pause()
                self._save(uow, item, AuditAction.DEACTIVATE)

    def resume(self, item_id: int) -> None:
        """Propose it again from today on, without the dates that went by in the meantime."""
        with self._uow_factory() as uow:
            item = _get(uow, item_id)
            if not item.is_active:
                item.resume(business_today())
                self._save(uow, item, AuditAction.RESTORE)

    def delete(self, item_id: int) -> None:
        """Stop proposing it for good. The movements already registered stay."""
        with self._uow_factory() as uow:
            uow.recurring.delete(_get(uow, item_id))
            uow.commit()

    def get_page(self) -> RecurringPageDTO:
        """Return everything that repeats and the dates that wait for an answer."""
        today = business_today()
        with self._uow_factory() as uow:
            items = uow.recurring.list_all()
            accounts = uow.accounts.list_all()
            cards = {}
            if any(account.card is not None for account in accounts):
                totals = uow.movements.net_totals_by_account()
                cards = review_cards(uow, accounts, totals, today)
            resolved = read_answers(uow, items, today) if items else {}
            names = _Names.build(accounts, uow.categories.list_all() if items else ())
        return RecurringPageDTO(
            items=tuple(
                _to_dto(item, names, item.next_date(today, resolved.get(item.id, ())))
                for item in items
            ),
            upcoming=_with_cards(
                _merge_upcoming(items, resolved, names, today), accounts, cards, today
            ),
        )

    def confirm(self, item_id: int, due_on: date, data: ConfirmInput, *, ask: bool = False) -> None:
        """Register the movement or transfer of a date, together with its answer.

        With `ask`, a movement that looks like a mistake raises NeedsConfirmationError.
        """
        with self._uow_factory() as uow:
            item = self._get_open(uow, item_id, due_on)
            if item.kind is RecurringKind.TRANSFER:
                transfer = TransferService.add(
                    uow,
                    TransferInput(
                        from_account_id=item.account_id,
                        to_account_id=item.to_account_id,
                        amount=data.amount,
                        occurred_on=data.occurred_on,
                        description=item.name,
                    ),
                )
                record = {"transfer_id": transfer.id}
            else:
                movement = MovementService.add(
                    uow,
                    MovementInput(
                        account_id=item.account_id,
                        kind=MovementKind(item.kind.value),
                        amount=data.amount,
                        occurred_on=data.occurred_on,
                        description=item.name,
                        category_id=item.category_id,
                    ),
                )
                if ask:
                    ask_about(uow, movement)
                record = {"movement_id": movement.id}
            uow.recurring.resolve(
                ResolvedDate(item.id, due_on, ResolutionStatus.CONFIRMED, **record)
            )
            uow.commit()

    def skip(self, item_id: int, due_on: date) -> None:
        """Answer that nothing happened on that date."""
        with self._uow_factory() as uow:
            item = self._get_open(uow, item_id, due_on)
            uow.recurring.resolve(ResolvedDate(item.id, due_on, ResolutionStatus.SKIPPED))
            uow.commit()

    def list_records(self, item_id: int) -> tuple[RecurringRecordDTO, ...]:
        """Return the dates already answered, from the newest."""
        with self._uow_factory() as uow:
            return tuple(
                RecurringRecordDTO(
                    id=record.resolved.id,
                    due_on=record.resolved.due_on,
                    status=record.resolved.status,
                    amount=record.amount,
                    is_deleted=record.is_deleted,
                )
                for record in uow.recurring.list_records(item_id)
            )

    def reopen(self, item_id: int, due_on: date) -> None:
        """Propose a date again, unless what it registered is still in force."""
        with self._uow_factory() as uow:
            item = _get(uow, item_id)
            records = uow.recurring.list_records(item_id)
            record = next((r for r in records if r.resolved.due_on == due_on), None)
            if record is None:
                return
            if record.resolved.status is ResolutionStatus.CONFIRMED and not record.is_deleted:
                raise ConflictError(
                    "Esa fecha tiene un movimiento registrado. Para volver a proponerla, "
                    "elimínalo primero en Movimientos."
                )
            if not item.proposes(due_on, business_today()):
                raise ConflictError(
                    "Esa fecha ya no se propone: el recurrente está en pausa, cambió de fechas "
                    "o pasó más de un año."
                )
            uow.recurring.reopen(record.resolved)
            uow.commit()

    @staticmethod
    def _get_open(uow: UnitOfWork, item_id: int, due_on: date) -> RecurringItem:
        """Return the item when that date still waits for an answer."""
        item = _get(uow, item_id)
        today = business_today()
        if due_on in read_answers(uow, [item], today).get(item_id, ()):
            raise ConflictError("Esa fecha ya está resuelta. Actualiza la pantalla con F5.")
        if not item.proposes(due_on, today):
            raise ConflictError("Esa fecha ya no se propone. Actualiza la pantalla con F5.")
        return item

    @staticmethod
    def _save(uow: UnitOfWork, item: RecurringItem, action: AuditAction | None = None) -> int:
        item_id = uow.recurring.save(item, audit_action=action).id
        uow.commit()
        return item_id


@dataclass(frozen=True, slots=True)
class _Names:
    accounts: Mapping[int, str]
    categories: Mapping[int, str]

    @classmethod
    def build(cls, accounts: Iterable[Account], categories: Iterable[Category]) -> _Names:
        return cls({a.id: a.name for a in accounts}, {c.id: c.name for c in categories})


def list_upcoming(
    uow: UnitOfWork,
    accounts: Sequence[Account],
    categories: Iterable[Category],
    cards: Mapping[int, CardStatus],
    today: date,
) -> tuple[UpcomingDTO, ...]:
    """Return the late dates and those of the next days, with a single extra query at most."""
    items = uow.recurring.list_all(active_only=True)
    answers = read_answers(uow, items, today) if items else {}
    recurring = _merge_upcoming(items, answers, _Names.build(accounts, categories), today)
    return _with_cards(recurring, accounts, cards, today)


def _with_cards(
    recurring: tuple[UpcomingDTO, ...],
    accounts: Iterable[Account],
    cards: Mapping[int, CardStatus],
    today: date,
) -> tuple[UpcomingDTO, ...]:
    payments = card_payments(accounts, cards, recurring, today)
    return tuple(merge(recurring, payments, key=lambda entry: entry.due_on))


def _merge_upcoming(
    items: Sequence[RecurringItem],
    resolved: Mapping[int, Collection[date]],
    names: _Names,
    today: date,
) -> tuple[UpcomingDTO, ...]:
    until = today + timedelta(days=DAYS_AHEAD)

    return tuple(
        UpcomingDTO(
            item_id=item.id,
            name=item.name,
            kind=item.kind,
            amount=item.amount,
            due_on=due_on,
            days_left=(due_on - today).days,
            account_name=names.accounts[item.account_id],
            to_account_name=names.accounts.get(item.to_account_id),
            category_name=names.categories.get(item.category_id),
            to_account_id=item.to_account_id,
        )
        for item, due_on in list_open_dates(items, resolved, today, until)
    )


def list_open_dates(
    items: Iterable[RecurringItem],
    answers: Mapping[int, Collection[date]],
    today: date,
    until: date,
) -> Iterator[tuple[RecurringItem, date]]:
    """Join the dates of every item in order, calculating only those that are used."""

    def dates(item: RecurringItem) -> Iterator[tuple[RecurringItem, date]]:
        for due_on in item.open_dates(today, until, answers.get(item.id, ())):
            yield item, due_on

    return merge(*(dates(item) for item in items if item.is_active), key=lambda entry: entry[1])


def _to_dto(item: RecurringItem, names: _Names, next_on: date | None) -> RecurringDTO:
    return RecurringDTO(
        id=item.id,
        name=item.name,
        kind=item.kind,
        amount=item.amount,
        account_id=item.account_id,
        account_name=names.accounts[item.account_id],
        to_account_id=item.to_account_id,
        to_account_name=names.accounts.get(item.to_account_id),
        category_id=item.category_id,
        category_name=names.categories.get(item.category_id),
        frequency=item.frequency,
        next_on=next_on,
        ends_on=item.ends_on,
        is_active=item.is_active,
    )


def read_answers(
    uow: UnitOfWork, items: Sequence[RecurringItem], today: date
) -> Mapping[int, Collection[date]]:
    """Return the answers that matter now, not those of every past year."""
    since = today - timedelta(days=MAX_DAYS_LATE)
    return uow.recurring.resolved_dates([item.id for item in items], since)


def _get(uow: UnitOfWork, item_id: int) -> RecurringItem:
    item = uow.recurring.get_by_id(item_id)
    if item is None:
        raise NotFoundError("Ese recurrente ya no existe. Actualiza la pantalla con F5.")
    return item


def _check_first_date(day: date) -> None:
    check_date(day)
    if day < business_today() - timedelta(days=MAX_DAYS_LATE):
        raise ValidationError(
            "La próxima fecha no puede ser de hace más de un año: esos pagos ya no se proponen."
        )


def _check_references(
    uow: UnitOfWork, data: RecurringInput, current: RecurringItem | None = None
) -> Account:
    account = require_account(
        uow, data.account_id, current_id=current.account_id if current else None
    )
    if data.kind is RecurringKind.INCOME and account.nature is not AccountNature.ASSET:
        raise ValidationError(
            "Los ingresos solo se registran en cuentas con dinero tuyo, no en deudas."
        )
    if data.to_account_id is not None:
        destination = require_account(
            uow, data.to_account_id, current_id=current.to_account_id if current else None
        )
        check_convertible(account.currency, destination.currency)
    if data.category_id is not None:
        require_category(uow, data.category_id, current_id=current.category_id if current else None)
    return account
