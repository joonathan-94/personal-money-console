from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from money_console.application import AccountInput, AppServices
from money_console.application.errors import ConflictError
from money_console.domain.enums import AccountType, CurrencyUnit
from money_console.domain.period import Period
from money_console.infrastructure.seeds import demo
from money_console.infrastructure.unit_of_work import SqlAlchemyUnitOfWork

pytestmark = pytest.mark.integration


@pytest.fixture
def services(session_factory) -> AppServices:
    return AppServices.build(lambda: SqlAlchemyUnitOfWork(session_factory), None)


@pytest.fixture
def allow_test_database(monkeypatch) -> None:
    """The seed rejects this database on purpose; the fixtures empty it afterwards."""
    monkeypatch.setattr(demo, "ALLOWED_SUFFIXES", ("_test",))


def test_other_databases_are_rejected(integration_engine, services) -> None:
    with pytest.raises(ConflictError, match="_dev o _demo"):
        demo.load_demo(integration_engine)
    assert services.accounts.list_all() == ()


@pytest.mark.usefixtures("allow_test_database")
def test_demo_is_loaded_once(integration_engine, services) -> None:
    assert demo.load_demo(integration_engine).loaded
    current = Period.current()
    accounts = services.accounts.list_all()
    total = services.movements.search().total
    assert len(accounts) == 6
    assert all(account.name.endswith("(demo)") for account in accounts)
    assert total > 100
    closed = services.budgets.get_period(current.shift(-1)).budgets
    assert closed
    assert all(budget.is_closed for budget in closed)
    assert len(services.goals.list_all()) == 3
    assert len(services.reviews.list_all()) == 2
    overview = services.dashboard.get().overview
    assert overview.missing_rates == frozenset()
    assert all(month.expense.is_positive for month in overview.months[:-1])

    result = demo.load_demo(integration_engine, extra_movements=25)
    assert (result.loaded, result.extra_movements) == (False, 25)
    assert services.movements.search().total == total + 25
    assert demo.load_demo(integration_engine, extra_movements=25).extra_movements == 0


@pytest.mark.usefixtures("allow_test_database")
def test_demo_has_no_future_movements(integration_engine, services) -> None:
    today = Period.current().start
    demo.load_demo(integration_engine, today=today)
    assert services.movements.search(limit=1).items[0].occurred_on <= today


@pytest.mark.usefixtures("allow_test_database")
def test_demo_is_not_mixed_with_other_data(integration_engine, services) -> None:
    services.accounts.create(
        AccountInput("Mía", AccountType.CASH, CurrencyUnit.CLP, Decimal(0), date(2026, 1, 1))
    )
    with pytest.raises(ConflictError, match="cuentas propias"):
        demo.load_demo(integration_engine)
    assert len(services.accounts.list_all()) == 1


@pytest.mark.usefixtures("allow_test_database")
def test_a_failed_load_leaves_nothing(integration_engine, services, monkeypatch) -> None:
    def fail(_self) -> None:
        raise RuntimeError

    monkeypatch.setattr(demo._Demo, "_load_reviews", fail)
    with pytest.raises(RuntimeError):
        demo.load_demo(integration_engine)
    assert services.accounts.list_all() == ()
    assert services.categories.list_all() == ()
