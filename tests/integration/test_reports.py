from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from money_console.application import AccountInput, AppServices, MovementInput
from money_console.application.ports import ReportFilter
from money_console.domain.enums import AccountType, CurrencyUnit, KakeiboGroup, MovementKind
from money_console.domain.money import Money
from money_console.infrastructure.unit_of_work import SqlAlchemyUnitOfWork

pytestmark = pytest.mark.integration


def test_reports_read_the_real_database(session_factory) -> None:
    services = AppServices.build(lambda: SqlAlchemyUnitOfWork(session_factory), None)
    pesos, dollars = (
        services.accounts.create(
            AccountInput(
                currency.value, AccountType.CHECKING, currency, Decimal(100), date(2026, 1, 1)
            )
        ).id
        for currency in (CurrencyUnit.CLP, CurrencyUnit.USD)
    )
    food = services.categories.create("Comida", KakeiboGroup.SURVIVAL).id
    services.rates.register_manual(CurrencyUnit.USD, Decimal(900), date(2026, 1, 1))
    for account_id, amount in ((pesos, 500), (dollars, 2)):
        services.movements.create(
            MovementInput(
                account_id,
                MovementKind.EXPENSE,
                Decimal(amount),
                date(2026, 1, 31),
                category_id=food,
            )
        )

    january = (date(2026, 1, 1), date(2026, 1, 31))
    report = services.reports.generate(ReportFilter(*january))
    assert report.expense == Money(Decimal(2300), CurrencyUnit.CLP)
    assert [rate.value_clp for rate in report.rates] == [Decimal(900)]
    by_account = services.reports.generate(ReportFilter(*january, account_id=dollars))
    assert by_account.expense == Money(Decimal(1800), CurrencyUnit.CLP)

    overview = services.dashboard.get().overview
    assert overview.total == Money(Decimal(98 * 900 - 400), CurrencyUnit.CLP)
