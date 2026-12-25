from __future__ import annotations

from dataclasses import replace
from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session, sessionmaker

from money_console.application import AccountInput, AppServices, MovementInput, ReviewInput
from money_console.application.errors import ConflictError
from money_console.domain.enums import AccountType, CurrencyUnit, KakeiboGroup, MovementKind
from money_console.domain.kakeibo_review import KakeiboReview
from money_console.domain.period import Period
from money_console.infrastructure.unit_of_work import SqlAlchemyUnitOfWork

pytestmark = pytest.mark.integration

PERIOD = Period(2026, 2)
ANSWERS = ReviewInput(date(2026, 3, 1), summary="Texto privado", what_worked="Cocinar")


@pytest.fixture
def services(session_factory: sessionmaker[Session]) -> AppServices:
    return AppServices.build(lambda: SqlAlchemyUnitOfWork(session_factory), None)


def test_review_life_cycle_is_audited_without_its_content(session_factory, services) -> None:
    created = services.reviews.save(PERIOD, ANSWERS)
    edited = services.reviews.save(PERIOD, replace(ANSWERS, what_worked="Caminar"))
    assert edited == replace(created, what_worked="Caminar")
    older = services.reviews.save(PERIOD.shift(-2), ANSWERS)
    assert services.reviews.list_all() == (edited, older)
    services.reviews.delete(PERIOD)
    assert services.reviews.list_all() == (older,)

    with session_factory() as session:
        events = session.execute(
            text(
                "SELECT action, summary FROM audit_events "
                "WHERE entity_type = 'KakeiboReview' ORDER BY id"
            )
        ).all()
    assert [event.action for event in events] == ["CREATE", "UPDATE", "CREATE", "DELETE"]
    assert events[1].summary == "UPDATE review of 2026-02. Changed: what_worked."
    assert "privado" not in " ".join(event.summary for event in events)


def test_database_allows_one_review_per_month(session_factory, services) -> None:
    services.reviews.save(PERIOD, ANSWERS)
    with pytest.raises(ConflictError), SqlAlchemyUnitOfWork(session_factory) as uow:
        uow.reviews.save(KakeiboReview(PERIOD, date(2026, 3, 2), summary="Otra"))


def test_summary_only_adds_real_income_and_expenses(services) -> None:
    account = services.accounts.create(
        AccountInput(
            "Banco", AccountType.CHECKING, CurrencyUnit.CLP, Decimal(700), date(2026, 1, 1)
        )
    ).id
    category = services.categories.create("Café", KakeiboGroup.OPTIONAL).id
    for kind, amount, day in (
        (MovementKind.INCOME, 1000, PERIOD.start),
        (MovementKind.INCOME, 50, PERIOD.end),
        (MovementKind.EXPENSE, 300, PERIOD.end),
        (MovementKind.EXPENSE, 80, PERIOD.shift(-1).end),
        (MovementKind.EXPENSE, 9999, PERIOD.shift(1).start),
    ):
        services.movements.create(
            MovementInput(
                account,
                kind,
                Decimal(amount),
                day,
                category_id=category if kind is MovementKind.EXPENSE else None,
            )
        )
    services.movements.delete(services.movements.search().items[-2].id)  # The income of 1.000.
    view = services.reviews.get_period(PERIOD)
    assert (str(view.current.income), str(view.current.expense)) == ("$50", "$300")
    assert str(view.current.expense_by_group[KakeiboGroup.OPTIONAL]) == "$300"
    assert str(view.previous.net) == "-$80"
