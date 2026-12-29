from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal

import pytest

from money_console.domain.enums import CurrencyUnit
from money_console.domain.habits import (
    HALF_LIFE_DAYS,
    MAX_COMPLETIONS,
    PRICES_KEPT,
    Habits,
    PastMovement,
    Proposal,
)
from money_console.domain.money import Money
from money_console.domain.text import fold, meaning_of, words_of

TODAY = date(2026, 12, 29)
BANK, CASH, CLOSED = 1, 2, 3
FOOD, CAFES, HOME, OLD = 10, 20, 30, 40


def past(
    description: str | None,
    amount: str = "1000",
    category_id: int | None = FOOD,
    account_id: int = BANK,
    *,
    days_ago: int = 0,
    currency: CurrencyUnit = CurrencyUnit.CLP,
) -> PastMovement:
    day = TODAY - timedelta(days=days_ago)
    return PastMovement(description, category_id, account_id, Decimal(amount), currency, day)


def learn(*movements: PastMovement) -> Habits:
    """The repository returns them from the latest to the oldest."""
    newest_first = sorted(movements, key=lambda m: m.occurred_on, reverse=True)
    return Habits(
        newest_first, TODAY, accounts=(BANK, CASH), categories={FOOD: "", CAFES: "", HOME: ""}
    )


def completed(habits: Habits, typed: str) -> list[str]:
    return [completion.description for completion in habits.complete(typed)]


@pytest.mark.parametrize(
    ("text", "words"),
    [
        ("Café con Ñoño, 2º piso", ("cafe", "con", "nono", "2º", "piso")),
        ("  PAGO:  luz/agua ", ("pago", "luz", "agua")),
        ("Cafe\u0301s", ("cafes",)),  # The accent stored as a separate character.
        ("—", ()),
        ("", ()),
    ],
)
def test_words_are_compared_without_case_accents_or_symbols(text, words) -> None:
    assert words_of(text) == words


def test_folding_keeps_the_length_so_that_positions_stay_valid() -> None:
    for text in ("ÁRBOL Ñandú", "ﬁn ½ ŉ İ", "東京 🍜"):
        assert len(fold(text)) == len(text)


def test_the_meaning_leaves_out_the_words_that_only_connect() -> None:
    assert meaning_of(words_of("Pago de la luz")) == {"pago", "luz"}
    assert meaning_of(words_of("A la una")) == {"a", "la", "una"}  # There is nothing else.


def test_completions_start_like_any_word_whatever_the_case_or_the_accents() -> None:
    habits = learn(past("Supermercado Líder"), past("Líquido de frenos"), past("Farmacia"))
    assert completed(habits, "LI") == ["Líquido de frenos", "Supermercado Líder"]
    assert completed(habits, "lid") == ["Supermercado Líder"]
    assert completed(habits, "lider sup") == ["Supermercado Líder"]  # In any order.
    assert completed(habits, "super far") == completed(habits, "zzz") == []


def test_what_begins_like_the_text_goes_first_and_then_the_most_usual() -> None:
    habits = learn(
        *(past("Taza de café", days_ago=day) for day in range(9)),
        *(past("Café", days_ago=day) for day in range(3)),
        *(past("Cafetera", days_ago=day) for day in range(2)),
    )
    assert completed(habits, "caf") == ["Café", "Cafetera", "Taza de café"]


def test_what_is_recent_weighs_more_than_what_was_frequent_long_ago() -> None:
    old = (past("Gimnasio", days_ago=8 * HALF_LIFE_DAYS + day) for day in range(60))
    recent = (past("Piscina", days_ago=day) for day in (0, 7))
    assert completed(learn(*old, *recent), "") == ["Piscina", "Gimnasio"]


def test_without_a_text_the_completions_are_the_most_usual_ones() -> None:
    many = [past(f"Cosa {n}", days_ago=day) for n in range(10) for day in range(n + 1)]
    assert completed(learn(*many), "") == [f"Cosa {n}" for n in range(9, 9 - MAX_COMPLETIONS, -1)]
    assert completed(learn(*many), " — ") == completed(learn(*many), "")


def test_between_equals_the_latest_one_goes_first() -> None:
    habits = learn(past("Pan"), past("Palta"), past("Papas"), past(None), past("..."))
    assert completed(habits, "pa") == ["Pan", "Palta", "Papas"]
    assert completed(habits, "") == ["Pan", "Palta", "Papas"]


def test_a_description_is_offered_as_it_is_usually_written() -> None:
    habits = learn(
        past("cafe", days_ago=0), past("Café", CAFES, days_ago=1), past("Café", days_ago=2)
    )
    assert completed(habits, "caf") == ["Café"]


def test_a_completion_brings_its_category() -> None:
    habits = learn(past("Café", category_id=CAFES), past("Arriendo", category_id=OLD))
    (cafe,) = habits.complete("caf")
    (rent,) = habits.complete("arr")
    assert (cafe.category_id, rent.category_id) == (CAFES, None)


def test_a_known_description_recalls_what_goes_with_it() -> None:
    latest = past("Café", "2500", CAFES, CASH, days_ago=3)
    habits = learn(latest, past("CAFE", "2500", CAFES, CASH, days_ago=9), past("Pan"))
    assert habits.recall(" café ") == Proposal(
        CAFES, CASH, Money(Decimal(2500), CurrencyUnit.CLP), latest
    )


def test_what_is_not_clear_is_not_proposed() -> None:
    habits = learn(
        past("Almuerzo", "5000", CAFES, CASH, days_ago=1),
        past("Almuerzo", "7300", FOOD, BANK, days_ago=2),
    )
    proposal = habits.recall("Almuerzo")
    assert (proposal.category_id, proposal.account_id, proposal.amount) == (None, None, None)
    assert proposal.last.amount == 5000


def test_a_closed_account_or_category_does_not_stop_the_new_ones() -> None:
    before = (past("Café", category_id=OLD, account_id=CLOSED, days_ago=d) for d in range(5, 50))
    proposal = learn(*before, past("Café", category_id=CAFES, account_id=CASH)).recall("Café")
    assert (proposal.category_id, proposal.account_id) == (CAFES, CASH)


@pytest.mark.parametrize(
    ("newest_first", "proposed"),
    [
        (["8990"], None),  # Once does not make a habit.
        (["8990", "8990"], "8990"),
        (["10990", "8990", "8990"], "10990"),  # The price went up.
        (["10990", "8990"], None),
        (["2500", "2700", "2500", "3100"], None),
        (["23450", "18990", "31200", "25000"], None),
    ],
)
def test_the_amount_is_proposed_only_when_the_price_is_stable(newest_first, proposed) -> None:
    movements = [past("Netflix", price, days_ago=i) for i, price in enumerate(newest_first)]
    amount = learn(*movements).recall("netflix").amount
    assert amount == (Money(Decimal(proposed), CurrencyUnit.CLP) if proposed else None)


def test_old_prices_and_those_in_another_currency_do_not_count() -> None:
    stable = [past("Pan", "1500", days_ago=day) for day in range(PRICES_KEPT)]
    changing = [past("Pan", str(1000 + day), days_ago=100 + day) for day in range(40)]
    assert learn(*stable, *changing).recall("pan").amount.amount == 1500

    dollars = (
        past("Juego", "9.99", days_ago=n, currency=CurrencyUnit.USD, account_id=CASH)
        for n in (0, 30)
    )
    pesos = (past("Juego", str(9000 + n), days_ago=60 + n) for n in range(5))
    amount = learn(*dollars, *pesos).recall("juego").amount
    assert amount == Money(Decimal("9.99"), CurrencyUnit.USD)


def test_a_new_description_takes_only_the_category_of_similar_ones() -> None:
    habits = learn(
        past("Supermercado Líder", "20000", FOOD, CASH),
        past("Supermercado Jumbo", "20000", FOOD, CASH),
    )
    assert habits.recall("Supermercado Tottus") == Proposal(category_id=FOOD)
    assert habits.recall("Jumbo") == Proposal(category_id=FOOD)


def test_similar_descriptions_that_disagree_propose_nothing() -> None:
    habits = learn(
        past("Pago luz", category_id=HOME),
        past("Pago gimnasio", category_id=CAFES),
        past("Cena con Ana", category_id=CAFES),
    )
    assert habits.recall("Pago dentista") == Proposal()
    assert habits.recall("Regalo con cinta") == Proposal()  # «con» says nothing.


def test_numbers_and_connectors_do_not_make_two_descriptions_similar() -> None:
    habits = learn(
        past("Regalo 2026", category_id=HOME),
        past("Uber 12", category_id=CAFES),
        past("Café de la esquina", category_id=FOOD),
        past("De 15", category_id=FOOD),
    )
    for unrelated in ("Matrícula 2026", "2026", "de la", "De 20"):
        assert habits.recall(unrelated) == Proposal(), unrelated
    # What is left when they are taken out does tell.
    assert habits.recall("Uber 15") == Proposal(category_id=CAFES)
    assert habits.recall("Regalo 2027") == Proposal(category_id=HOME)


def test_without_history_there_is_nothing_to_propose() -> None:
    empty = Habits()
    assert empty.complete("") == empty.complete("a") == []
    assert empty.recall("") == empty.recall("Café") == Proposal()


def test_a_date_to_come_counts_as_today() -> None:
    habits = learn(past("Pasajes", days_ago=-200), past("Café"), past("Café", days_ago=1))
    assert completed(habits, "") == ["Café", "Pasajes"]
