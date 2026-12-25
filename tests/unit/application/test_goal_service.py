from __future__ import annotations

from dataclasses import replace
from datetime import date, timedelta
from decimal import Decimal

import pytest

from money_console.application import (
    AccountInput,
    AllocationInput,
    GoalInput,
    MovementInput,
    TransferInput,
)
from money_console.application.errors import ConflictError, ValidationError
from money_console.domain.enums import (
    AccountType,
    AllocationDirection,
    CurrencyUnit,
    GoalStatus,
    KakeiboGroup,
    MovementKind,
)
from money_console.domain.savings_goal import SavingsGoalValidationError

DAY = date(2026, 6, 10)
IN = AllocationDirection.CONTRIBUTION
OUT = AllocationDirection.WITHDRAWAL


def _account(services, name, account_type=AccountType.SAVINGS, currency=CurrencyUnit.CLP):
    return services.accounts.create(
        AccountInput(name, account_type, currency, Decimal(0), date(2026, 1, 1))
    ).id


@pytest.fixture
def bank(services) -> int:
    return _account(services, "Banco", AccountType.CHECKING)


@pytest.fixture
def savings(services) -> int:
    return _account(services, "Ahorro")


@pytest.fixture
def goal(services, savings):
    return services.goals.create(
        GoalInput("Viaje", Decimal(1000), CurrencyUnit.CLP, account_id=savings)
    )


@pytest.fixture
def transfer(services, bank, savings):
    return services.transfers.create(TransferInput(bank, savings, Decimal(600), DAY))


def _incoming(services, goal):
    return services.goals.list_linkable_movements(goal.id, IN)[0].id


def _goal(services):
    return services.goals.list_all(include_finished=True)[0]


def _balances(services) -> dict[str, Decimal]:
    return {a.name: a.balance.amount for a in services.accounts.list_all()}


def test_virtual_goal_never_touches_accounts(services, uow, bank) -> None:
    goal = services.goals.create(GoalInput("Viaje", Decimal(1000), CurrencyUnit.CLP))
    services.goals.allocate(goal.id, AllocationInput(IN, Decimal(1000), DAY))
    assert _goal(services).status is GoalStatus.ACHIEVED
    goal = services.goals.allocate(goal.id, AllocationInput(OUT, Decimal(250), DAY, note="Pasaje"))
    assert (goal.saved.amount, goal.remaining.amount, goal.percent) == (750, 250, 75)
    assert goal.status is GoalStatus.ACTIVE
    assert _balances(services) == {"Banco": 0}
    assert uow.movements.rows == {}

    with pytest.raises(ValidationError):
        services.goals.allocate(goal.id, AllocationInput(IN, Decimal(1)))


def test_goal_with_account_uses_its_movements(services, goal, transfer) -> None:
    movement_id = _incoming(services, goal)
    result = services.goals.allocate(goal.id, AllocationInput(IN, Decimal(400), None, movement_id))
    assert (result.saved.amount, result.allocations[0].occurred_on) == (400, DAY)
    assert _balances(services) == {"Ahorro": 600, "Banco": -600}

    # The rest can go to another goal, but the same money is never counted twice.
    other = services.goals.create(
        GoalInput("Auto", Decimal(500), CurrencyUnit.CLP, account_id=goal.account_id)
    )
    assert services.goals.list_linkable_movements(other.id, IN)[0].available.amount == 200
    with pytest.raises(ValidationError):
        services.goals.allocate(other.id, AllocationInput(IN, Decimal(201), None, movement_id))
    services.goals.allocate(other.id, AllocationInput(IN, Decimal(200), None, movement_id))
    assert services.goals.list_linkable_movements(other.id, IN) == ()


def test_only_suitable_movements_back_an_allocation(services, bank, goal, transfer) -> None:
    movements = {m.kind: m.id for m in services.movements.search().items}
    valid = AllocationInput(IN, Decimal(100), None, movements[MovementKind.TRANSFER_IN])
    for data in (
        replace(valid, movement_id=None, occurred_on=DAY),
        replace(valid, movement_id=movements[MovementKind.TRANSFER_OUT]),
        replace(valid, direction=OUT),
    ):
        with pytest.raises(SavingsGoalValidationError):
            services.goals.allocate(goal.id, data)
    virtual = services.goals.create(GoalInput("Virtual", Decimal(10), CurrencyUnit.CLP))
    with pytest.raises(SavingsGoalValidationError):
        services.goals.allocate(virtual.id, valid)


def test_allocations_follow_their_transfer(services, bank, savings, goal, transfer) -> None:
    allocation = AllocationInput(IN, Decimal(400), None, _incoming(services, goal))
    services.goals.allocate(goal.id, allocation)
    data = TransferInput(bank, savings, Decimal(600), DAY)

    later = date(2026, 6, 20)
    services.transfers.update(transfer.id, replace(data, amount=Decimal(400), occurred_on=later))
    assert _goal(services).allocations[0].occurred_on == later
    other = _account(services, "Otra")
    for change in ({"amount": Decimal(399)}, {"to_account_id": other}):
        with pytest.raises(ConflictError):
            services.transfers.update(transfer.id, replace(data, **change))

    services.transfers.delete(transfer.id)
    assert _goal(services).saved.is_zero
    services.transfers.restore(transfer.id)
    assert _goal(services).saved.amount == 400


def test_removed_allocation_does_not_return_with_its_movement(services, uow, savings, goal) -> None:
    income = MovementInput(savings, MovementKind.INCOME, Decimal(1000), DAY)
    movement = services.movements.create(income)
    data = AllocationInput(IN, Decimal(1000), None, movement.id)
    removed = services.goals.allocate(goal.id, data).allocations[0]
    services.goals.remove_allocation(removed.id)
    # The Windows clock is too coarse to tell apart two consecutive calls.
    uow.goals.allocations.rows[removed.id].deleted_at -= timedelta(seconds=1)
    assert services.movements.update(movement.id, replace(income, amount=Decimal(300))).id
    services.movements.delete(movement.id)
    services.movements.restore(movement.id)
    assert _goal(services).saved.is_zero


def test_savings_cannot_become_negative(services) -> None:
    goal = services.goals.create(GoalInput("Viaje", Decimal(1000), CurrencyUnit.CLP))
    with pytest.raises(ValidationError):
        services.goals.allocate(goal.id, AllocationInput(OUT, Decimal(1), DAY))


def test_contribution_is_kept_while_a_withdrawal_needs_it(services) -> None:
    goal = services.goals.create(GoalInput("Viaje", Decimal(1000), CurrencyUnit.CLP))
    contribution = services.goals.allocate(goal.id, AllocationInput(IN, Decimal(100), DAY))
    services.goals.allocate(goal.id, AllocationInput(OUT, Decimal(60), DAY))
    with pytest.raises(ValidationError):
        services.goals.remove_allocation(contribution.allocations[0].id)


def test_finished_goals_keep_history_and_reject_changes(services) -> None:
    data = GoalInput("Viaje", Decimal(1000), CurrencyUnit.CLP)
    goal = services.goals.create(data)
    goal = services.goals.allocate(goal.id, AllocationInput(IN, Decimal(100), DAY))
    for finish in (services.goals.close, services.goals.archive):
        finish(goal.id)
        assert services.goals.list_all() == ()
        assert _goal(services).saved.amount == 100
        with pytest.raises(SavingsGoalValidationError):
            services.goals.allocate(goal.id, AllocationInput(IN, Decimal(1), DAY))
        with pytest.raises(ConflictError):
            services.goals.update(goal.id, data)
        with pytest.raises(ConflictError):
            services.goals.remove_allocation(goal.allocations[0].id)
        assert services.goals.reopen(goal.id).status is GoalStatus.ACTIVE


def test_account_and_currency_rules(services, bank, savings, goal, transfer) -> None:
    dollars = _account(services, "Dólares", currency=CurrencyUnit.USD)
    card = _account(services, "Tarjeta", AccountType.CREDIT)
    data = GoalInput("Viaje", Decimal(1000), CurrencyUnit.CLP, account_id=savings)
    for account_id in (dollars, card):
        with pytest.raises(ValidationError):
            services.goals.create(replace(data, account_id=account_id))

    services.goals.allocate(
        goal.id, AllocationInput(IN, Decimal(100), None, _incoming(services, goal))
    )
    assert services.goals.update(goal.id, replace(data, target_amount=Decimal(100))).status is (
        GoalStatus.ACHIEVED
    )
    with pytest.raises(ConflictError):
        services.goals.update(goal.id, replace(data, account_id=bank))

    services.goals.create(GoalInput("Casa", Decimal(5), CurrencyUnit.USD, account_id=dollars))
    with pytest.raises(ConflictError):
        services.accounts.update(
            dollars,
            AccountInput("Dólares", AccountType.SAVINGS, CurrencyUnit.CLP, Decimal(0), DAY),
        )


def test_warns_when_the_account_no_longer_holds_the_savings(
    services, savings, goal, transfer
) -> None:
    services.goals.allocate(
        goal.id, AllocationInput(IN, Decimal(600), None, _incoming(services, goal))
    )
    assert not _goal(services).lacks_funds
    category = services.categories.create("Ocio", KakeiboGroup.OPTIONAL)
    services.movements.create(
        MovementInput(savings, MovementKind.EXPENSE, Decimal(100), DAY, category_id=category.id)
    )
    assert _goal(services).lacks_funds
    spent = services.goals.list_linkable_movements(goal.id, OUT)[0]
    services.goals.allocate(goal.id, AllocationInput(OUT, Decimal(100), None, spent.id))
    assert not _goal(services).lacks_funds
