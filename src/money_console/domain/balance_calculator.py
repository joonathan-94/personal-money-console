from __future__ import annotations

from collections.abc import Sequence
from decimal import Decimal

from money_console.domain.account import Account
from money_console.domain.enums import MovementDirection
from money_console.domain.money import Money
from money_console.domain.movement import Movement


class BalanceCalculator:
    @staticmethod
    def calculate_balance(account: Account, movements: Sequence[Movement]) -> Money:
        total = account.initial_balance.amount
        for mov in movements:
            if mov.account_id != account.id:
                continue
            if mov.is_deleted:
                continue
            if mov.amount.unit != account.currency:
                raise ValueError(
                    f"Movement {mov.id} unit ({mov.amount.unit}) "
                    f"does not match account currency ({account.currency})."
                )
            if mov.direction == MovementDirection.INFLOW:
                total += mov.amount.amount
            elif mov.direction == MovementDirection.OUTFLOW:
                total -= mov.amount.amount
        return Money(total, account.currency)

    @staticmethod
    def calculate_income_and_expense_totals(
        movements: Sequence[Movement],
    ) -> tuple[Decimal, Decimal]:
        """Calculate total real income and real expense excluding ADJUSTMENT and transfers.

        All counted movements must share one currency unit; convert or group them beforehand.
        """
        units = {
            mov.amount.unit
            for mov in movements
            if mov.counts_as_real_income or mov.counts_as_real_expense
        }
        if len(units) > 1:
            raise ValueError(
                f"Cannot total movements in different currencies: {', '.join(sorted(units))}."
            )
        total_income = Decimal("0")
        total_expense = Decimal("0")
        for mov in movements:
            if mov.counts_as_real_income:
                total_income += mov.amount.amount
            elif mov.counts_as_real_expense:
                total_expense += mov.amount.amount
        return total_income, total_expense
