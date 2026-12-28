from __future__ import annotations

from dataclasses import replace
from datetime import date, timedelta
from decimal import Decimal

import pytest

from money_console.application import (
    AccountInput,
    ConfirmInput,
    RecurringInput,
    checks,
    dashboard_service,
    recurring_service,
)
from money_console.application.errors import ConflictError, NotFoundError, ValidationError
from money_console.domain.enums import (
    AccountType,
    AuditAction,
    CurrencyUnit,
    Frequency,
    KakeiboGroup,
    MovementKind,
    RecurringKind,
    ResolutionStatus,
)
from money_console.domain.recurring import RecurringValidationError

TODAY = date(2026, 12, 28)
CLP, USD, UF = CurrencyUnit.CLP, CurrencyUnit.USD, CurrencyUnit.UF


@pytest.fixture(autouse=True)
def set_today(monkeypatch):
    def change(day: date) -> None:
        for module in (recurring_service, dashboard_service, checks):
            monkeypatch.setattr(module, "business_today", lambda: day)

    change(TODAY)
    return change


@pytest.fixture
def accounts(services) -> dict[str, int]:
    return {
        name: services.accounts.create(
            AccountInput(name, account_type, currency, Decimal(0), date(2026, 1, 1))
        ).id
        for name, account_type, currency in (
            ("Banco", AccountType.CHECKING, CLP),
            ("Ahorro", AccountType.SAVINGS, CLP),
            ("Tarjeta", AccountType.CREDIT, CLP),
            ("Dólares", AccountType.SAVINGS, USD),
            ("Fondo UF", AccountType.SAVINGS, UF),
        )
    }


@pytest.fixture
def rent(services, accounts) -> RecurringInput:
    home = services.categories.create("Vivienda", KakeiboGroup.SURVIVAL).id
    return RecurringInput(
        "Arriendo",
        RecurringKind.EXPENSE,
        Decimal(385_000),
        accounts["Banco"],
        Frequency.MONTHLY,
        TODAY,
        category_id=home,
    )


def _saving(accounts, to: str = "Ahorro", **changes) -> RecurringInput:
    data = RecurringInput(
        "Ahorro del mes",
        RecurringKind.TRANSFER,
        Decimal(90_000),
        accounts["Banco"],
        Frequency.MONTHLY,
        TODAY,
        to_account_id=accounts[to],
    )
    return replace(data, **changes)


def _dates(services) -> list[tuple[str, str]]:
    return [(entry.name, str(entry.due_on)) for entry in services.recurring.get_page().upcoming]


def test_nothing_is_registered_until_the_user_confirms(services, uow, rent) -> None:
    item_id = services.recurring.create(replace(rent, next_on=date(2026, 11, 28)))
    page = services.recurring.get_page()
    assert services.dashboard.get().upcoming == page.upcoming
    assert [entry.days_left for entry in page.upcoming] == [-30, 0]
    assert page.upcoming[0].is_late
    assert not page.upcoming[1].is_late
    assert not uow.movements.rows

    services.recurring.confirm(
        item_id, date(2026, 11, 28), ConfirmInput(Decimal(391_500), date(2026, 11, 30))
    )
    (movement,) = services.movements.search().items
    assert (movement.kind, movement.amount.amount) == (MovementKind.EXPENSE, 391_500)
    assert (movement.description, movement.category_name) == ("Arriendo", "Vivienda")
    assert movement.occurred_on == date(2026, 11, 30)
    assert _dates(services) == [("Arriendo", "2026-12-28")]
    assert services.recurring.get_page().items[0].amount.amount == 385_000


def test_a_date_is_answered_only_once(services, uow, rent) -> None:
    item_id = services.recurring.create(rent)
    data = ConfirmInput(Decimal(385_000), TODAY)
    services.recurring.confirm(item_id, TODAY, data)
    for repeat in (
        lambda: services.recurring.confirm(item_id, TODAY, data),
        lambda: services.recurring.skip(item_id, TODAY),
    ):
        with pytest.raises(ConflictError, match="ya está resuelta"):
            repeat()
    with pytest.raises(ConflictError, match="ya no se propone"):
        services.recurring.confirm(item_id, TODAY + timedelta(days=1), data)
    assert len(uow.movements.rows) == 1


def test_a_date_can_be_confirmed_in_advance(services, rent) -> None:
    item_id = services.recurring.create(replace(rent, next_on=date(2027, 1, 5)))
    services.recurring.confirm(item_id, date(2027, 1, 5), ConfirmInput(Decimal(1), TODAY))
    page = services.recurring.get_page()
    assert (page.upcoming, page.items[0].next_on) == ((), date(2027, 2, 5))


def test_dates_of_every_item_are_joined_in_order(services, accounts, rent) -> None:
    services.recurring.create(
        _saving(accounts, frequency=Frequency.WEEKLY, next_on=date(2026, 12, 21))
    )
    services.recurring.create(rent)
    services.recurring.create(
        RecurringInput(
            "Sueldo",
            RecurringKind.INCOME,
            Decimal(1_180_000),
            accounts["Banco"],
            Frequency.MONTHLY,
            date(2027, 1, 1),
        )
    )
    assert _dates(services) == [
        ("Ahorro del mes", "2026-12-21"),
        ("Ahorro del mes", "2026-12-28"),
        ("Arriendo", "2026-12-28"),
        ("Sueldo", "2027-01-01"),
        ("Ahorro del mes", "2027-01-04"),
        ("Ahorro del mes", "2027-01-11"),
        ("Ahorro del mes", "2027-01-18"),
        ("Ahorro del mes", "2027-01-25"),
    ]


def test_confirming_a_transfer_moves_money_between_accounts(services, uow, accounts) -> None:
    services.rates.register_manual(USD, Decimal(900), date(2026, 12, 1))
    for data in (_saving(accounts), _saving(accounts, "Dólares", name="Compra de dólares")):
        item_id = services.recurring.create(data)
        services.recurring.confirm(item_id, TODAY, ConfirmInput(data.amount, TODAY))
    balances = {account.name: account.balance.amount for account in services.accounts.list_all()}
    assert (balances["Banco"], balances["Ahorro"], balances["Dólares"]) == (-180_000, 90_000, 100)
    assert len(uow.transfers.rows) == 2


def test_nothing_is_kept_when_the_movement_is_rejected(services, uow, rent, accounts) -> None:
    item_id = services.recurring.create(rent)
    before = uow.commits
    with pytest.raises(ValidationError, match="Revisa el año"):
        services.recurring.confirm(item_id, TODAY, ConfirmInput(Decimal(1), date(2206, 1, 1)))
    services.accounts.deactivate(accounts["Banco"])
    with pytest.raises(ValidationError, match="está inactiva"):
        services.recurring.confirm(item_id, TODAY, ConfirmInput(Decimal(1), TODAY))
    assert (uow.commits - before, uow.recurring.answers.rows) == (1, {})


def test_a_skipped_or_deleted_date_can_be_proposed_again(services, rent) -> None:
    recurring = services.recurring
    item_id = recurring.create(replace(rent, next_on=date(2026, 11, 28)))
    recurring.skip(item_id, date(2026, 11, 28))
    recurring.confirm(item_id, TODAY, ConfirmInput(Decimal(385_000), TODAY))
    confirmed, skipped = recurring.list_records(item_id)
    assert (confirmed.status, confirmed.can_reopen) == (ResolutionStatus.CONFIRMED, False)
    assert (skipped.amount, skipped.can_reopen) == (None, True)

    recurring.reopen(item_id, date(2026, 11, 28))
    with pytest.raises(ConflictError, match="elimínalo primero"):
        recurring.reopen(item_id, TODAY)
    services.movements.delete(services.movements.search().items[0].id)
    assert recurring.list_records(item_id)[0].can_reopen
    recurring.reopen(item_id, TODAY)
    assert _dates(services) == [("Arriendo", "2026-11-28"), ("Arriendo", "2026-12-28")]


def test_a_date_out_of_the_schedule_stays_answered(services, rent) -> None:
    item_id = services.recurring.create(rent)
    services.recurring.skip(item_id, TODAY)
    services.recurring.pause(item_id)
    with pytest.raises(ConflictError, match="ya no se propone"):
        services.recurring.reopen(item_id, TODAY)
    assert len(services.recurring.list_records(item_id)) == 1


def test_a_paused_item_proposes_nothing_and_comes_back_without_old_dates(
    services, uow, rent, set_today
) -> None:
    item_id = services.recurring.create(replace(rent, next_on=date(2026, 12, 31)))
    services.recurring.pause(item_id)
    set_today(date(2027, 2, 15))
    page = services.recurring.get_page()
    assert (page.upcoming, page.items[0].is_active) == ((), False)
    services.recurring.resume(item_id)
    assert _dates(services) == [("Arriendo", "2027-02-28")]
    assert services.recurring.get_page().items[0].next_on == date(2027, 2, 28)
    assert uow.recurring.actions == [None, AuditAction.DEACTIVATE, AuditAction.RESTORE]


def test_editing_the_amount_keeps_the_day_of_the_month(services, rent, set_today) -> None:
    item_id = services.recurring.create(replace(rent, next_on=date(2026, 12, 31)))
    services.recurring.skip(item_id, date(2026, 12, 31))
    set_today(date(2027, 1, 31))
    services.recurring.skip(item_id, date(2027, 1, 31))
    shown = services.recurring.get_page().items[0]
    assert shown.next_on == date(2027, 2, 28)
    services.recurring.update(
        item_id, replace(rent, amount=Decimal(400_000), next_on=shown.next_on)
    )
    services.recurring.skip(item_id, date(2027, 2, 28))
    assert services.recurring.get_page().items[0].next_on == date(2027, 3, 31)


def test_editing_the_dates_starts_again_from_the_new_one(services, rent) -> None:
    item_id = services.recurring.create(replace(rent, next_on=date(2026, 10, 5)))
    assert len(services.recurring.get_page().upcoming) == 4
    services.recurring.update(item_id, replace(rent, next_on=date(2027, 1, 10)))
    assert _dates(services) == [("Arriendo", "2027-01-10")]
    services.recurring.update(
        item_id, replace(rent, next_on=date(2027, 1, 10), frequency=Frequency.WEEKLY)
    )
    assert [day for _name, day in _dates(services)] == ["2027-01-10", "2027-01-17", "2027-01-24"]


def test_deleting_keeps_what_was_registered(services, uow, rent) -> None:
    item_id = services.recurring.create(rent)
    services.recurring.confirm(item_id, TODAY, ConfirmInput(Decimal(385_000), TODAY))
    services.recurring.delete(item_id)
    assert services.recurring.get_page().items == ()
    assert services.movements.search().total == 1
    with pytest.raises(NotFoundError):
        services.recurring.delete(item_id)


def test_rejected_items(services, accounts, rent) -> None:
    create = services.recurring.create
    with pytest.raises(ValidationError, match="más de un año"):
        create(replace(rent, next_on=TODAY - timedelta(days=367)))
    with pytest.raises(ValidationError, match="Revisa el año"):
        create(replace(rent, next_on=date(2206, 1, 1)))
    with pytest.raises(ValidationError, match="cuentas con dinero tuyo"):
        create(
            replace(
                rent, kind=RecurringKind.INCOME, category_id=None, account_id=accounts["Tarjeta"]
            )
        )
    with pytest.raises(ValidationError, match="entre USD y UF"):
        create(_saving(accounts, "Fondo UF", account_id=accounts["Dólares"]))
    with pytest.raises(RecurringValidationError, match="requiere una categoría"):
        create(replace(rent, category_id=None))
    services.accounts.deactivate(accounts["Ahorro"])
    with pytest.raises(ValidationError, match="está inactiva"):
        create(_saving(accounts))


def test_inactive_references_do_not_prevent_other_changes(services, accounts, rent) -> None:
    item_id = services.recurring.create(rent)
    services.accounts.deactivate(accounts["Banco"])
    services.categories.deactivate(rent.category_id)
    services.recurring.update(item_id, replace(rent, amount=Decimal(1)))
    assert services.recurring.get_page().items[0].amount.amount == 1


def test_an_account_with_recurring_items_keeps_its_currency(services, accounts) -> None:
    services.recurring.create(_saving(accounts))
    for name in ("Banco", "Ahorro"):
        data = AccountInput(name, AccountType.SAVINGS, USD, Decimal(0), date(2026, 1, 1))
        with pytest.raises(ConflictError, match="con recurrentes"):
            services.accounts.update(accounts[name], data)
