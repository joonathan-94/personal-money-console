from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal

import pytest

from money_console.domain.doubts import (
    MIN_IN_CATEGORY,
    MIN_WITH_DESCRIPTION,
    Usual,
    find_pending,
    find_repeated,
    find_usual,
)
from money_console.domain.enums import CurrencyUnit, Frequency, RecurringKind
from money_console.domain.habits import PastMovement
from money_console.domain.money import Money
from money_console.domain.recurring import RecurringItem

TODAY = date(2026, 12, 29)
BANK, CASH = 1, 2
FOOD, TRANSPORT = 10, 20


def movement(
    description: str | None = None,
    amount: str = "2500",
    *,
    day: int = 0,
    category_id: int | None = FOOD,
    account_id: int = BANK,
    currency: CurrencyUnit = CurrencyUnit.CLP,
) -> PastMovement:
    """`day` counts from today: -1 is yesterday."""
    occurred_on = TODAY + timedelta(days=day)
    return PastMovement(
        description, category_id, account_id, Decimal(amount), currency, occurred_on
    )


def many(amounts: str, description: str | None = None) -> list[PastMovement]:
    return [movement(description, a, day=-3 * n) for n, a in enumerate(amounts.split(), 1)]


# Repeated


@pytest.mark.parametrize("day", [0, -3, 3])
@pytest.mark.parametrize("description", ["Café", "CAFE", "Café con Ana"])
def test_the_same_amount_and_description_a_few_days_apart_may_be_repeated(day, description) -> None:
    stored = movement("Café", day=day, account_id=CASH, category_id=TRANSPORT)
    assert find_repeated(movement(description), [stored]) == stored


@pytest.mark.parametrize(
    "stored",
    [
        movement("Café", day=-4),
        movement("Café", amount="2600"),
        movement("Café", currency=CurrencyUnit.USD),
        movement("Pan"),
        movement("Cuota 3 de 12"),
    ],
)
def test_what_differs_enough_is_not_repeated(stored) -> None:
    assert find_repeated(movement("Café"), [stored]) is None
    assert find_repeated(movement("Cuota 4 de 12"), [stored]) is None


def test_without_a_description_only_the_same_day_place_and_account_are_suspicious() -> None:
    new = movement()
    assert find_repeated(new, [movement("Café")]) is not None
    assert find_repeated(new, [movement()]) is not None
    assert find_repeated(movement("Café"), [movement()]) is not None
    assert find_repeated(new, [movement(day=-1)]) is None
    assert find_repeated(new, [movement(category_id=TRANSPORT)]) is None
    assert find_repeated(new, [movement(account_id=CASH)]) is None


def test_the_closest_one_is_returned() -> None:
    far, near = movement("Café", day=-3), movement("Café", day=1)
    assert find_repeated(movement("Café"), [far, near]) == near


def test_what_already_repeats_as_often_is_a_habit() -> None:
    twice_a_day = [movement("Bus", day=-30), movement("Bus", day=-30)]
    assert find_repeated(movement("Bus"), [movement("Bus"), *twice_a_day]) is None

    every_day = [movement("Almuerzo", day=-1), movement("Almuerzo", day=-2)]
    assert find_repeated(movement("Almuerzo"), every_day) is None
    # But never two on the same day.
    assert find_repeated(movement("Almuerzo", day=-1), every_day) == every_day[0]


def test_a_habit_is_also_learned_without_descriptions() -> None:
    twice_a_day = [movement(category_id=TRANSPORT, day=-9) for _ in range(2)]
    today = movement(category_id=TRANSPORT)
    assert find_repeated(today, [today]) == today
    assert find_repeated(today, [today, *twice_a_day]) is None


# Far above the usual


def test_an_extra_zero_stands_out() -> None:
    past = many("21000 25000 18000 30000 24000 26000 22000 27000")
    usual = Usual(Money(Decimal(24500), CurrencyUnit.CLP), is_of_description=False)
    assert find_usual(movement(amount="250000"), past) == usual
    assert find_usual(movement(amount="60000"), past) is None


def test_a_category_with_very_different_amounts_needs_a_much_bigger_one() -> None:
    past = many("1000 90000 3000 60000 2000 120000 40000 5000")
    assert find_usual(movement(amount="149000"), past) is None
    assert find_usual(movement(amount="400000"), past) is not None


def test_what_was_already_spent_once_is_no_surprise() -> None:
    past = many("20000 20000 20000 20000 20000 20000 20000 200000")
    assert find_usual(movement(amount="250000"), past) is None
    assert find_usual(movement(amount="250001"), past) is not None


def test_the_same_description_is_a_better_reference_than_the_category() -> None:
    rent = many("450000 450000 450000 450000 450000", "Arriendo")
    small = many("3000 2000 4000 3000 2500 3500 3000 2000 1000 5000 3000 4000", "Ferretería")
    assert find_usual(movement("Arriendo", "470000"), rent + small) is None
    usual = find_usual(movement("ferreteria", "100000"), rent + small)
    assert usual == Usual(Money(Decimal(3000), CurrencyUnit.CLP), is_of_description=True)


def test_without_enough_history_nothing_is_said() -> None:
    few = many(" ".join(["1000"] * (MIN_IN_CATEGORY - 1)))
    assert find_usual(movement(amount="900000"), few) is None
    assert find_usual(movement(amount="900000"), [*few, movement(amount="1000")]) is not None

    own = many(" ".join(["1000"] * (MIN_WITH_DESCRIPTION - 1)), "Café")
    assert find_usual(movement("Café", "900000"), own) is None
    assert find_usual(movement("Café", "900000"), [*own, movement("Café", "1000")]) is not None
    assert find_usual(movement(), []) is None


def test_each_currency_is_compared_with_itself() -> None:
    pesos = many("20000 21000 22000 23000 24000 25000 26000 27000")
    assert find_usual(movement(amount="900", currency=CurrencyUnit.USD), pesos) is None


def test_the_usual_amount_is_rounded_to_its_currency() -> None:
    past = [
        movement(amount=amount, currency=CurrencyUnit.USD)
        for amount in ("1.01", "1.02", "1.03", "1.04", "1.05", "1.06", "1.07", "1.08")
    ]
    usual = find_usual(movement(amount="90", currency=CurrencyUnit.USD), past)
    assert str(usual.amount) == "USD 1,05"


def test_an_income_is_compared_only_with_the_ones_of_the_same_name() -> None:
    def income(description: str, amount: str, day: int = -30) -> PastMovement:
        return movement(description, amount, day=day, category_id=None)

    salary = [income("Sueldo", "900000", -30 * n) for n in range(1, 7)]
    gifts = [income("Regalo", "10000", -n) for n in range(1, 4)]
    assert find_usual(income("Sueldo", "9000000", 0), salary + gifts) is not None
    assert find_usual(income("Bono anual", "9000000", 0), salary + gifts) is None


# Pending in the recurring items


def item(name: str = "Arriendo", *, amount: str = "450000", day: int = 0, **changes):
    return RecurringItem(
        id=changes.pop("id", 7),
        name=name,
        kind=RecurringKind.EXPENSE,
        amount=Money(Decimal(amount), CurrencyUnit.CLP),
        account_id=BANK,
        category_id=FOOD,
        frequency=Frequency.MONTHLY,
        starts_on=TODAY + timedelta(days=day),
        **changes,
    )


@pytest.mark.parametrize("day", [-7, 0, 7])
def test_a_recurring_date_nearby_may_be_waiting_for_it(day) -> None:
    rent = item(day=day)
    found = find_pending(movement("Pago arriendo", "460000"), [rent], {}, TODAY)
    assert found == (rent, TODAY + timedelta(days=day))


def test_it_is_also_recognized_by_its_amount_category_and_account() -> None:
    rent = item()
    assert find_pending(movement("Depto", "450000"), [rent], {}, TODAY) is not None
    assert find_pending(movement(None, "450000"), [rent], {}, TODAY) is not None
    assert find_pending(movement("Depto", "451000"), [rent], {}, TODAY) is None
    assert find_pending(movement("Depto", "450000", account_id=CASH), [rent], {}, TODAY) is None


def test_an_answered_or_distant_date_is_not_waiting() -> None:
    new = movement("Arriendo", "450000")
    assert find_pending(new, [item()], {7: {TODAY}}, TODAY) is None
    assert find_pending(new, [item(day=8)], {}, TODAY) is None
    assert find_pending(new, [item(day=-8, ends_on=TODAY)], {}, TODAY) is None


def test_the_closest_pending_date_is_returned() -> None:
    near, far = item(day=2, id=1), item(day=-5, id=2)
    assert find_pending(movement("Arriendo"), [far, near], {}, TODAY).item is near
