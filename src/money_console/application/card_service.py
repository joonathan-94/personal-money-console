"""What each credit card asks for, and the detail of its statements."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from datetime import date
from decimal import Decimal

from money_console.application.dto import StatementDTO, StatementLineDTO, UpcomingDTO
from money_console.application.errors import NotFoundError
from money_console.application.ports import CardMovement, UnitOfWork, UnitOfWorkFactory
from money_console.domain.account import Account
from money_console.domain.credit_card import (
    CardEntry,
    CardStatus,
    balance_before,
    first_day_needed,
    review_card,
)
from money_console.domain.enums import MovementDirection, RecurringKind
from money_console.domain.money import Money
from money_console.domain.period import business_today


class CardService:
    def __init__(self, uow_factory: UnitOfWorkFactory) -> None:
        self._uow_factory = uow_factory

    def get_statement(self, account_id: int, day: date | None = None) -> StatementDTO:
        """Return the statement that includes a day; by default, the latest that closed."""
        today = business_today()
        with self._uow_factory() as uow:
            account = uow.accounts.get_by_id(account_id)
            if account is None or account.card is None:
                raise NotFoundError("Esa tarjeta ya no tiene día de corte. Actualiza con F5.")
            terms = account.card
            current = terms.statement_of(today)
            shown = terms.statement_of(day) if day else terms.shift(current, -1)
            movements = uow.movements.list_for_cards({account_id: shown.start})
            debt = _debt(account, uow.movements.net_totals_by_account())

        # The initial debt has no movement, but it was also owed since some day.
        sources: list[tuple[CardEntry, CardMovement | None]] = [
            (_to_entry(account, m), m) for m in movements
        ]
        if not account.initial_balance.is_zero:
            opening = CardEntry(account.initial_balance_date, -account.initial_balance)
            sources.insert(0, (opening, None))
        entries = [entry for entry, _ in sources]
        lines = []
        for entry, movement in sources:
            asked = entry.asked_in(terms, shown)
            if asked is not None:
                number, amount = asked
                lines.append(
                    StatementLineDTO(
                        occurred_on=entry.occurred_on,
                        kind=movement.kind if movement else None,
                        description=movement.description if movement else None,
                        amount=amount,
                        installment=number,
                        installments=entry.installments,
                    )
                )
        is_future = shown.start > today
        previous = None if is_future else balance_before(terms, debt, entries, shown)
        return StatementDTO(
            statement=shown,
            is_closed=shown.closing < today,
            previous_balance=previous,
            lines=tuple(sorted(lines, key=lambda line: line.occurred_on)),
            total=sum((line.amount for line in lines), start=previous or debt - debt),
            has_previous=shown.start > account.initial_balance_date,
            has_next=shown < current
            or any(
                e.amount.is_positive and e.left_after(terms, shown).is_positive for e in entries
            ),
        )


def review_cards(
    uow: UnitOfWork, accounts: Iterable[Account], net_totals: Mapping[int, Decimal], today: date
) -> dict[int, CardStatus]:
    """Return where each card with a closing day stands, with a single query for all of them."""
    cards = {a.id: a for a in accounts if a.card is not None and a.is_active}
    if not cards:
        return {}
    entries: dict[int, list[CardEntry]] = {
        card.id: [CardEntry(card.initial_balance_date, -card.initial_balance)]
        for card in cards.values()
    }
    since = {card.id: first_day_needed(card.card, today) for card in cards.values()}
    for movement in uow.movements.list_for_cards(since):
        entries[movement.account_id].append(_to_entry(cards[movement.account_id], movement))
    return {
        card.id: review_card(card.card, _debt(card, net_totals), entries[card.id], today)
        for card in cards.values()
    }


def card_payments(
    accounts: Iterable[Account],
    statuses: Mapping[int, CardStatus],
    recurring: Iterable[UpcomingDTO],
    today: date,
) -> list[UpcomingDTO]:
    """Return the payment that each card waits for, by date.

    A card would appear twice if a recurring transfer is going to pay it in time.
    """
    planned: dict[int | None, date] = {}
    for entry in recurring:
        planned.setdefault(entry.to_account_id, entry.due_on)  # They come by date.
    payments = [
        UpcomingDTO(
            item_id=None,
            card_id=account.id,
            name=f"Pagar {account.name}",
            kind=RecurringKind.TRANSFER,
            amount=status.to_pay,
            due_on=status.pay_by,
            days_left=(status.pay_by - today).days,
            account_name=account.name,
            to_account_name=None,
            category_name=None,
        )
        for account in accounts
        if (status := statuses.get(account.id)) is not None
        and status.to_pay.is_positive
        and planned.get(account.id, date.max) > status.pay_by
    ]
    return sorted(payments, key=lambda payment: payment.due_on)


def _debt(account: Account, net_totals: Mapping[int, Decimal]) -> Money:
    total = Money(net_totals.get(account.id, Decimal(0)), account.currency)
    return -(account.initial_balance + total)


def _to_entry(account: Account, movement: CardMovement) -> CardEntry:
    sign = 1 if movement.direction is MovementDirection.OUTFLOW else -1
    return CardEntry(
        movement.occurred_on,
        Money(sign * movement.amount, account.currency),
        movement.installments or 1,
    )
