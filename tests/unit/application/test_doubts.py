"""What the application asks before saving, and what it proposes from the past."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace
from datetime import date, timedelta
from decimal import Decimal

import pytest

from money_console.application import AccountInput, ConfirmInput, MovementInput, RecurringInput
from money_console.application.errors import NeedsConfirmationError
from money_console.domain.enums import (
    AccountType,
    CurrencyUnit,
    Frequency,
    KakeiboGroup,
    MovementDirection,
    MovementKind,
    RecurringKind,
)
from money_console.domain.period import business_today

TODAY = business_today()


@pytest.fixture
def accounts(services) -> dict[str, int]:
    return {
        name: services.accounts.create(
            AccountInput(name, kind, CurrencyUnit.CLP, Decimal(0), date(2020, 1, 1))
        ).id
        for name, kind in (("Banco", AccountType.CHECKING), ("Efectivo", AccountType.CASH))
    }


@pytest.fixture
def coffee(services, accounts) -> MovementInput:
    return MovementInput(
        account_id=accounts["Efectivo"],
        kind=MovementKind.EXPENSE,
        amount=Decimal(2500),
        occurred_on=TODAY,
        description="Café",
        category_id=services.categories.create("Cafetería", KakeiboGroup.OPTIONAL).id,
    )


@pytest.fixture
def salary(accounts) -> MovementInput:
    return MovementInput(
        account_id=accounts["Banco"],
        kind=MovementKind.INCOME,
        amount=Decimal(900_000),
        occurred_on=TODAY,
        description="Sueldo",
    )


@pytest.fixture
def doubt_of(uow) -> Callable[..., str]:
    """Run something that must ask and return the question, checking that nothing is kept."""

    def run(operation: Callable[..., object], *args: object) -> str:
        stored = dict(uow.movements.rows)
        with pytest.raises(NeedsConfirmationError) as raised:
            operation(*args, ask=True)
        assert uow.movements.rows == stored
        return str(raised.value)

    return run


def _repeat(services, data: MovementInput, times: int, *, every: int = 3) -> None:
    for number in range(1, times + 1):
        day = data.occurred_on - timedelta(days=every * number)
        services.movements.create(replace(data, occurred_on=day))


def test_the_same_purchase_twice_is_asked_about(services, coffee, doubt_of) -> None:
    services.movements.create(coffee, ask=True)
    question = doubt_of(services.movements.create, coffee)
    day = f"{TODAY.day:02}-{TODAY.month:02}-{TODAY.year}"
    assert question == f"Ya registraste «Café» por $2.500 el {day} en Efectivo. ¿Es otro?"


def test_without_descriptions_the_question_names_the_kind(services, coffee, salary, doubt_of):
    for data, what in ((coffee, "un gasto de $2.500"), (salary, "un ingreso de $900.000")):
        bare = replace(data, description=None)
        services.movements.create(bare, ask=True)
        assert f"Ya registraste {what} el " in doubt_of(services.movements.create, bare)


def test_nothing_is_asked_unless_requested(services, coffee, uow) -> None:
    for _ in range(3):
        services.movements.create(coffee)
    assert len(uow.movements.rows) == 3


def test_an_adjustment_is_repeated_only_in_the_same_direction(services, coffee, doubt_of) -> None:
    more = replace(
        coffee,
        kind=MovementKind.ADJUSTMENT,
        category_id=None,
        direction=MovementDirection.INFLOW,
    )
    services.movements.create(more, ask=True)
    services.movements.create(replace(more, direction=MovementDirection.OUTFLOW), ask=True)
    assert "Ya registraste «Café»" in doubt_of(services.movements.create, more)


def test_an_amount_far_above_the_usual_is_asked_about(services, coffee, salary, doubt_of):
    _repeat(services, coffee, 6)
    question = doubt_of(services.movements.create, replace(coffee, amount=Decimal(25_000)))
    assert question == (
        "$25.000 es mucho más de lo habitual en «Café», donde sueles gastar cerca de $2.500. "
        "Revisa el monto."
    )
    _repeat(services, replace(coffee, description=None), 8, every=5)
    unknown = replace(coffee, description="Torta", amount=Decimal(80_000))
    assert "en la categoría Cafetería, donde" in doubt_of(services.movements.create, unknown)

    _repeat(services, salary, 6, every=30)
    more = replace(salary, amount=Decimal(9_000_000))
    assert "donde sueles recibir cerca de $900.000" in doubt_of(services.movements.create, more)


def test_editing_asks_only_when_something_comparable_changes(services, coffee, doubt_of) -> None:
    services.movements.create(coffee)
    tag = services.tags.create("viaje")
    other = services.movements.create(replace(coffee, amount=Decimal(9000)), ask=True)
    question = doubt_of(services.movements.update, other.id, coffee)
    assert "Ya registraste «Café»" in question

    twin = services.movements.create(coffee)  # Accepted.
    tagged = replace(coffee, tag_ids=frozenset({tag.id}))
    assert services.movements.update(twin.id, tagged, ask=True).tags == (tag,)


def test_a_movement_is_not_compared_with_itself(services, coffee) -> None:
    movement = services.movements.create(coffee)
    yesterday = replace(coffee, occurred_on=TODAY - timedelta(days=1))
    assert services.movements.update(movement.id, yesterday, ask=True).occurred_on < TODAY


@pytest.fixture
def rent(services, accounts, coffee) -> int:
    return services.recurring.create(
        RecurringInput(
            "Arriendo",
            RecurringKind.EXPENSE,
            Decimal(450_000),
            accounts["Banco"],
            Frequency.MONTHLY,
            TODAY,
            category_id=coffee.category_id,
        )
    )


def test_what_a_recurring_item_still_proposes_is_asked_about(
    services, coffee, salary, rent, doubt_of
) -> None:
    paid = replace(coffee, description="Pago arriendo", amount=Decimal(460_000))
    question = doubt_of(services.movements.create, paid)
    assert "«Arriendo» está pendiente en Recurrentes para el " in question
    services.movements.create(replace(salary, description="Arriendo"), ask=True)  # Another kind.

    services.recurring.skip(rent, TODAY)
    assert services.movements.create(paid, ask=True).description == "Pago arriendo"


def test_confirming_a_date_already_registered_by_hand_is_asked_about(
    services, coffee, rent, accounts, doubt_of
) -> None:
    data = ConfirmInput(Decimal(450_000), TODAY)
    by_hand = replace(coffee, description="Arriendo", amount=Decimal(450_000))
    services.movements.create(by_hand)
    question = doubt_of(services.recurring.confirm, rent, TODAY, data)
    # Its own date is no reason to ask.
    assert question.startswith("Ya registraste «Arriendo»") and "\n" not in question


def test_confirming_what_is_new_asks_nothing(services, rent, uow) -> None:
    services.recurring.confirm(rent, TODAY, ConfirmInput(Decimal(450_000), TODAY), ask=True)
    assert [m.description for m in uow.movements.rows.values()] == ["Arriendo"]


def test_several_doubts_are_asked_together(services, coffee, rent, doubt_of) -> None:
    big = replace(coffee, description="Arriendo", amount=Decimal(450_000))
    _repeat(services, replace(coffee, description="Pan"), 8)
    services.movements.create(big)
    lines = doubt_of(services.movements.create, big).split("\n")
    assert [line.split()[0] for line in lines] == ["Ya", "«Arriendo»"]
    doubled = replace(big, amount=Decimal(900_000))
    lines = doubt_of(services.movements.create, doubled).split("\n")
    assert [line.split()[0] for line in lines] == ["$900.000", "«Arriendo»"]


def test_habits_come_from_the_movements_of_that_kind(services, coffee, salary, accounts) -> None:
    _repeat(services, coffee, 2)
    services.movements.create(replace(coffee, description=None))
    services.movements.create(salary)
    habits = services.movements.get_habits(
        MovementKind.EXPENSE, accounts=set(accounts.values()), categories={coffee.category_id}
    )
    assert [c.description for c in habits.complete("")] == ["Café"]
    proposal = habits.recall("cafe")
    assert proposal.category_id == coffee.category_id
    assert proposal.account_id == accounts["Efectivo"]
    assert str(proposal.amount) == "$2.500"


def test_what_happened_too_long_ago_is_forgotten(services, coffee) -> None:
    services.movements.create(replace(coffee, occurred_on=TODAY - timedelta(days=800)))
    habits = services.movements.get_habits(MovementKind.EXPENSE, accounts=(), categories=())
    assert habits.complete("") == []
