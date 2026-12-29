from __future__ import annotations

from dataclasses import replace
from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session, sessionmaker

from money_console.application import AccountInput, AppServices, TransferInput
from money_console.application.errors import ValidationError
from money_console.domain.enums import AccountType, CurrencyUnit, KakeiboGroup
from money_console.infrastructure.unit_of_work import SqlAlchemyUnitOfWork

pytestmark = pytest.mark.integration

DAY = date(2026, 6, 10)
INCOMPLETE_TRANSFERS = """
    SELECT count(*)
    FROM transfers t
    LEFT JOIN movements o ON o.transfer_id = t.id AND o.kind = 'TRANSFER_OUT'
    LEFT JOIN movements i ON i.transfer_id = t.id AND i.kind = 'TRANSFER_IN'
    WHERE o.id IS NULL OR i.id IS NULL
        OR o.deleted_at IS DISTINCT FROM t.deleted_at
        OR i.deleted_at IS DISTINCT FROM t.deleted_at
        OR (o.account_id, o.amount, o.currency, o.occurred_on)
            <> (t.from_account_id, t.source_amount, t.source_currency, t.occurred_on)
        OR (i.account_id, i.amount, i.currency, i.occurred_on)
            <> (t.to_account_id, t.destination_amount, t.destination_currency, t.occurred_on)
"""


@pytest.fixture
def services(session_factory: sessionmaker[Session]) -> AppServices:
    return AppServices.build(lambda: SqlAlchemyUnitOfWork(session_factory), None)


@pytest.fixture
def transfer_data(services: AppServices) -> TransferInput:
    """A transfer from pesos to dollars with a fee."""
    bank, dollars = (
        services.accounts.create(
            AccountInput(name, AccountType.SAVINGS, currency, Decimal(0), date(2026, 1, 1))
        ).id
        for name, currency in (("Banco", CurrencyUnit.CLP), ("Dólares", CurrencyUnit.USD))
    )
    services.rates.register_manual(CurrencyUnit.USD, Decimal("950.5"), date(2026, 6, 1))
    category = services.categories.create("Comisiones", KakeiboGroup.EXTRA)
    return TransferInput(
        bank,
        dollars,
        Decimal(100000),
        DAY,
        fee_amount=Decimal(1500),
        fee_category_id=category.id,
    )


def _scalar(session_factory: sessionmaker[Session], query: str) -> int:
    with session_factory() as session:
        return session.execute(text(query)).scalar_one()


def test_transfer_life_cycle_stays_consistent(session_factory, services, transfer_data) -> None:
    def balances() -> list[str]:
        assert _scalar(session_factory, INCOMPLETE_TRANSFERS) == 0
        return [str(account.balance) for account in services.accounts.list_all()]

    transfer = services.transfers.create(transfer_data)
    assert balances() == ["-$101.500", "USD 105,21"]
    services.transfers.update(transfer.id, replace(transfer_data, amount=Decimal(50000)))
    assert balances() == ["-$51.500", "USD 52,60"]

    services.transfers.update(transfer.id, replace(transfer_data, fee_amount=None))
    services.transfers.update(transfer.id, replace(transfer_data, fee_amount=Decimal(2000)))
    services.transfers.delete(transfer.id)
    assert balances() == ["$0", "USD 0,00"]
    restored = services.transfers.restore(transfer.id)
    assert balances() == ["-$102.000", "USD 105,21"]
    assert restored == services.transfers.get(transfer.id)

    actions = (
        "SELECT string_agg(action, ',' ORDER BY id) FROM audit_events "
        "WHERE entity_type = 'Transfer'"
    )
    # Adding the fee again changed another movement, not the transfer.
    assert _scalar(session_factory, actions) == "CREATE,UPDATE,UPDATE,SOFT_DELETE,RESTORE"


def test_failure_in_the_fee_rolls_back_everything(session_factory, services, transfer_data) -> None:
    too_large = replace(transfer_data, fee_amount=Decimal(10) ** 15)
    audited = _scalar(session_factory, "SELECT count(*) FROM audit_events")
    with pytest.raises(ValidationError):
        services.transfers.create(too_large)
    assert _scalar(session_factory, "SELECT count(*) FROM transfers") == 0
    assert _scalar(session_factory, "SELECT count(*) FROM movements") == 0
    assert _scalar(session_factory, "SELECT count(*) FROM audit_events") == audited

    transfer = services.transfers.create(transfer_data)
    with pytest.raises(ValidationError):
        services.transfers.update(transfer.id, too_large)
    assert services.transfers.get(transfer.id) == transfer
