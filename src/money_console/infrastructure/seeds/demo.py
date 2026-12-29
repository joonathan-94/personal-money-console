"""Load fictitious data to try the application, take screenshots or measure it.

python -m money_console.infrastructure.seeds.demo --database-url URL --confirm
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from types import TracebackType
from typing import Any, Self
from uuid import UUID, uuid5

from sqlalchemy import Engine, func, insert, select
from sqlalchemy.orm import Session

from money_console.application import (
    AllocationInput,
    AppServices,
    BudgetInput,
    GoalInput,
    MovementInput,
    PlanInput,
    RecurringInput,
    ReviewInput,
    TransferInput,
)
from money_console.application.errors import ApplicationError, ConflictError
from money_console.application.ports import MovementFilter
from money_console.bootstrap import resolve_alembic_script_location
from money_console.config.settings import load_settings, require_database_url
from money_console.domain.account import Account
from money_console.domain.credit_card import CardTerms
from money_console.domain.enums import (
    AccountNature,
    AccountType,
    AllocationDirection,
    CurrencyUnit,
    Frequency,
    KakeiboGroup,
    MovementDirection,
    MovementKind,
    RecurringKind,
)
from money_console.domain.money import Money
from money_console.domain.period import Period, business_today
from money_console.infrastructure.database import (
    check_database_diagnostics,
    create_engine_from_url,
    create_session_factory,
)
from money_console.infrastructure.models import Movement as DBMovement
from money_console.infrastructure.unit_of_work import SqlAlchemyUnitOfWork

ALLOWED_SUFFIXES = ("_dev", "_demo")
DEMO_NAMESPACE = UUID("5b0f6a52-3c0e-4d5c-9a35-0f7d3f0c2a10")
MONTHS = 6
CHUNK = 5_000

CHECKING, WALLET, PIGGY_BANK, SAVINGS, CARD, DOLLARS, VOLUME = (
    "Cuenta Vista",
    "Billetera",
    "Alcancía",
    "Ahorro emergencias",
    "Tarjeta de crédito",
    "Cuenta USD",
    "Cuenta de volumen",
)
CARD_TERMS = CardTerms(
    closing_day=20,
    due_day=5,
    credit_limit=Money(Decimal(1_500_000), CurrencyUnit.CLP),
    minimum_percent=Decimal(5),
)
ACCOUNTS = (
    (CHECKING, AccountType.CHECKING, CurrencyUnit.CLP, 420_000),
    (WALLET, AccountType.CASH, CurrencyUnit.CLP, 35_000),
    (PIGGY_BANK, AccountType.CASH, CurrencyUnit.CLP, 12_500),
    (SAVINGS, AccountType.SAVINGS, CurrencyUnit.CLP, 600_000),
    (CARD, AccountType.CREDIT, CurrencyUnit.CLP, -145_000),
    (DOLLARS, AccountType.SAVINGS, CurrencyUnit.USD, 250),
)
HOME = "Vivienda y servicios básicos"
TAGS = ("viaje", "hogar", "trabajo", "regalo", "emergencia")
EXTRA_CATEGORY = ("Mascotas", KakeiboGroup.EXTRA)
# Invented values: month offset, UF and USD.
RATES = ((-6, "40110.55", "931.20"), (-3, "40685.10", "948.75"), (-1, "41020.35", "939.40"))

# Day, account, category, amount, description and tags of what is spent every month.
MONTHLY_EXPENSES = (
    (3, CHECKING, HOME, 385_000, "Arriendo", ("hogar",)),
    (5, CHECKING, HOME, 48_900, "Luz y agua", ("hogar",)),
    (6, CHECKING, "Alimentación", 92_400, "Supermercado", ("hogar",)),
    (8, WALLET, "Transporte", 18_000, "Carga de transporte", ("trabajo",)),
    (9, CARD, "Restaurantes y cafeterías", 24_500, "Almuerzo con amigos", ()),
    (11, CARD, "Ocio", 12_900, "Cine", ()),
    (13, WALLET, "Alimentación", 21_300, "Feria", ("hogar",)),
    (14, CHECKING, "Salud", 27_800, "Farmacia", ()),
    (16, CARD, "Compras personales", 45_900, "Ropa", ()),
    (18, CARD, "Libros y educación", 19_900, "Libro", ()),
    (20, CHECKING, "Alimentación", 78_600, "Supermercado", ("hogar",)),
    (21, WALLET, "Restaurantes y cafeterías", 6_800, "Café", ("trabajo",)),
    (23, CHECKING, "Mascotas", 31_500, "Alimento y veterinario", ("hogar",)),
    (26, CARD, "Cursos y desarrollo", 29_900, "Curso en línea", ("trabajo",)),
)


@dataclass(frozen=True, slots=True)
class DemoResult:
    loaded: bool
    extra_movements: int


class _JoinedTransaction:
    """Lets every use case join one transaction, which only the seed commits."""

    def __init__(self, uow: SqlAlchemyUnitOfWork) -> None:
        self._uow = uow

    def __getattr__(self, name: str) -> Any:
        return getattr(self._uow, name)

    def __enter__(self) -> Self:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        return None

    def commit(self) -> None:
        """Leave the changes pending until the whole seed is complete."""


def load_demo(engine: Engine, *, today: date | None = None, extra_movements: int = 0) -> DemoResult:
    """Load everything in one transaction. Loading it again changes nothing."""
    today = today or business_today()
    session_factory = create_session_factory(engine)
    with session_factory() as session:
        database = session.scalar(select(func.current_database()))
    if not str(database).endswith(ALLOWED_SUFFIXES):
        raise ConflictError(
            f"La base «{database}» no es de demostración: su nombre debe terminar en "
            f"{' o '.join(ALLOWED_SUFFIXES)}."
        )
    with SqlAlchemyUnitOfWork(session_factory) as uow:
        existing = {account.uuid for account in uow.accounts.list_all()}
        if existing - {_demo_uuid(name) for name in (*(a[0] for a in ACCOUNTS), VOLUME)}:
            raise ConflictError(
                f"La base «{database}» ya tiene cuentas propias. Los datos de demostración "
                "no se mezclan con otros: usa una base vacía."
            )
        services = AppServices.build(lambda: _JoinedTransaction(uow), None)
        loaded = _demo_uuid(CHECKING) not in existing
        if loaded:
            _Demo(uow, services, today).load()
        add_volume = extra_movements > 0 and _demo_uuid(VOLUME) not in existing
        if add_volume:
            _load_volume(uow, uow._session, today, extra_movements)
        uow.commit()
    return DemoResult(loaded, extra_movements if add_volume else 0)


def _demo_uuid(name: str) -> UUID:
    return uuid5(DEMO_NAMESPACE, name)


def _save_account(
    uow: SqlAlchemyUnitOfWork,
    name: str,
    account_type: AccountType,
    currency: CurrencyUnit,
    balance: int,
    opened_on: date,
) -> int:
    is_credit = account_type is AccountType.CREDIT
    return uow.accounts.save(
        Account(
            name=f"{name} (demo)",
            account_type=account_type,
            nature=AccountNature.LIABILITY if is_credit else AccountNature.ASSET,
            currency=currency,
            initial_balance=Money(Decimal(balance), currency),
            initial_balance_date=opened_on,
            card=CARD_TERMS if is_credit else None,
            uuid=_demo_uuid(name),
        )
    ).id


class _Demo:
    def __init__(self, uow: SqlAlchemyUnitOfWork, services: AppServices, today: date) -> None:
        self._uow = uow
        self._services = services
        self._today = today
        self._current = Period(today.year, today.month)
        self._first = self._current.shift(1 - MONTHS)

    def load(self) -> None:
        self._load_catalogs()
        for index in range(MONTHS):
            self._load_month(index, self._first.shift(index))
        self._load_goals()
        self._load_budgets()
        self._load_reviews()
        self._load_recurring()
        self._load_plans()

    def _load_catalogs(self) -> None:
        services = self._services
        self._accounts = {
            name: _save_account(self._uow, name, account_type, currency, balance, self._first.start)
            for name, account_type, currency, balance in ACCOUNTS
        }
        services.categories.apply_base_seed()
        if self._uow.categories.get_by_name(EXTRA_CATEGORY[0]) is None:
            services.categories.create(*EXTRA_CATEGORY)
        self._categories = {
            category.name: category.id for category in services.categories.list_all()
        }
        existing_tags = {tag.name: tag.id for tag in services.tags.list_all()}
        self._tags = {
            name: existing_tags.get(name) or services.tags.create(name).id for name in TAGS
        }
        for offset, uf, usd in RATES:
            day = self._current.shift(offset).start
            services.rates.register_manual(CurrencyUnit.UF, Decimal(uf), day, "demo")
            services.rates.register_manual(CurrencyUnit.USD, Decimal(usd), day, "demo")

    def _load_month(self, index: int, period: Period) -> None:
        self._move(period, 1, CHECKING, MovementKind.INCOME, 1_180_000, "Sueldo", tags=("trabajo",))
        if index % 3 == 1:
            self._move(period, 17, CHECKING, MovementKind.INCOME, 160_000, "Trabajo independiente")
        for position, (day, account, category, amount, text, tags) in enumerate(MONTHLY_EXPENSES):
            # Some variation, always the same, so the charts look real.
            varied = amount * (90 + (index * 7 + position * 13) % 21) // 100 // 10 * 10
            self._move(period, day, account, MovementKind.EXPENSE, varied, text, category, tags)
        self._transfer(period, 2, CHECKING, WALLET, 60_000, "Retiro de efectivo")
        self._transfer(period, 4, CHECKING, SAVINGS, 90_000, "Ahorro del mes")
        if index > 0:
            self._pay_card(period)
        if index % 2 == 0:
            self._transfer(period, 10, WALLET, PIGGY_BANK, 8_000, "Monedas a la alcancía")
        if index in (1, 4):
            self._transfer(period, 12, CHECKING, DOLLARS, 95_000, "Compra de dólares", fee=1_900)
        if index == 2:
            self._move(
                period, 19, CARD, MovementKind.EXPENSE, 89_000, "Pasajes", "Ocio", ("viaje",)
            )
            self._move(
                period,
                22,
                WALLET,
                MovementKind.ADJUSTMENT,
                1_500,
                "Diferencia al contar",
                direction=MovementDirection.OUTFLOW,
            )
        if index == 4:
            self._move(
                period,
                12,
                CARD,
                MovementKind.EXPENSE,
                239_940,
                "Audífonos",
                "Compras personales",
                installments=6,
            )
        if index == 3:
            self._move(
                period,
                15,
                CHECKING,
                MovementKind.EXPENSE,
                64_000,
                "Reparación urgente",
                "Imprevistos",
                ("emergencia", "hogar"),
            )

    def _pay_card(self, period: Period) -> None:
        """Pay before its due date all that the card asked for the month before."""
        closing = period.shift(-1).start.replace(day=CARD_TERMS.closing_day)
        statement = self._services.cards.get_statement(self._accounts[CARD], closing)
        amount = int(statement.total.amount)
        self._transfer(period, 4, CHECKING, CARD, amount, "Pago de tarjeta")

    def _move(
        self,
        period: Period,
        day: int,
        account: str,
        kind: MovementKind,
        amount: int,
        text: str,
        category: str | None = None,
        tags: Sequence[str] = (),
        direction: MovementDirection | None = None,
        installments: int | None = None,
    ) -> None:
        occurred_on = period.start.replace(day=day)
        if occurred_on > self._today:
            return
        self._services.movements.create(
            MovementInput(
                self._accounts[account],
                kind,
                Decimal(amount),
                occurred_on,
                f"{text} (demo)",
                category_id=self._categories[category] if category else None,
                direction=direction,
                tag_ids=frozenset(self._tags[name] for name in tags),
                installments=installments,
            )
        )

    def _transfer(
        self,
        period: Period,
        day: int,
        source: str,
        destination: str,
        amount: int,
        text: str,
        fee: int | None = None,
    ) -> None:
        occurred_on = period.start.replace(day=day)
        if occurred_on > self._today:
            return
        self._services.transfers.create(
            TransferInput(
                self._accounts[source],
                self._accounts[destination],
                Decimal(amount),
                occurred_on,
                f"{text} (demo)",
                fee_amount=Decimal(fee) if fee else None,
                fee_category_id=self._categories["Otros"] if fee else None,
            )
        )

    def _load_goals(self) -> None:
        goals = self._services.goals
        deadline = self._current.shift(8).end
        for name, account, target, share in (
            ("Fondo de emergencia", SAVINGS, 1_500_000, 90_000),
            ("Regalos de cumpleaños", PIGGY_BANK, 24_000, 8_000),
        ):
            account_id = self._accounts[account]
            goal = goals.create(
                GoalInput(f"{name} (demo)", Decimal(target), CurrencyUnit.CLP, deadline, account_id)
            )
            deposits = self._uow.movements.search(
                MovementFilter(account_id=account_id, direction=MovementDirection.INFLOW)
            )
            for deposit in deposits:
                goals.allocate(
                    goal.id,
                    AllocationInput(
                        AllocationDirection.CONTRIBUTION, Decimal(share), movement_id=deposit.id
                    ),
                )
        trip = goals.create(
            GoalInput("Viaje al sur (demo)", Decimal(450_000), CurrencyUnit.CLP, deadline)
        )
        for index in range(MONTHS - 1):
            is_withdrawal = index == 3
            goals.allocate(
                trip.id,
                AllocationInput(
                    AllocationDirection.WITHDRAWAL
                    if is_withdrawal
                    else AllocationDirection.CONTRIBUTION,
                    Decimal(30_000 if is_withdrawal else 65_000),
                    self._first.shift(index).start,
                    note="Datos de demostración",
                ),
            )

    def _load_budgets(self) -> None:
        budgets, previous = self._services.budgets, self._current.shift(-1)
        for period in (previous, self._current):
            for group, amount in (
                (KakeiboGroup.SURVIVAL, 760_000),
                (KakeiboGroup.OPTIONAL, 85_000),
                (KakeiboGroup.CULTURE, 55_000),
            ):
                budgets.create(BudgetInput(period, Decimal(amount), kakeibo_group=group))
            budgets.create(
                BudgetInput(period, Decimal(25_000), category_id=self._categories["Mascotas"])
            )
        budgets.close_period(previous)

    def _load_recurring(self) -> None:
        """Start with what is not registered yet: something late, today and next month."""
        following = self._current.shift(1).start
        expense, checking = RecurringKind.EXPENSE, self._accounts[CHECKING]
        for name, kind, amount, frequency, next_on, category in (
            (
                "Clase de guitarra",
                expense,
                12_000,
                Frequency.WEEKLY,
                self._today - timedelta(days=2),
                "Cursos y desarrollo",
            ),
            ("Internet", expense, 21_990, Frequency.MONTHLY, self._today, HOME),
            ("Sueldo", RecurringKind.INCOME, 1_180_000, Frequency.MONTHLY, following, None),
            ("Arriendo", expense, 385_000, Frequency.MONTHLY, following.replace(day=3), HOME),
            (
                "Ahorro del mes",
                RecurringKind.TRANSFER,
                90_000,
                Frequency.MONTHLY,
                following.replace(day=4),
                None,
            ),
            (
                "Permiso de circulación",
                expense,
                96_000,
                Frequency.YEARLY,
                self._today + timedelta(days=90),
                "Transporte",
            ),
        ):
            is_transfer = kind is RecurringKind.TRANSFER
            self._services.recurring.create(
                RecurringInput(
                    f"{name} (demo)",
                    kind,
                    Decimal(amount),
                    checking,
                    frequency,
                    next_on,
                    to_account_id=self._accounts[SAVINGS] if is_transfer else None,
                    category_id=self._categories[category] if category else None,
                )
            )

    def _load_plans(self) -> None:
        for period in (self._current.shift(-1), self._current):
            self._services.plans.save(period, PlanInput(Decimal(1_180_000), Decimal(90_000)))

    def _load_reviews(self) -> None:
        for offset, summary, worked, improve, savings in (
            (
                -2,
                "Mes con un gasto imprevisto en casa.",
                "Cocinar en casa casi todos los días.",
                "Reservar algo cada mes para reparaciones.",
                "Pude mantener el ahorro del fondo de emergencia.",
            ),
            (
                -1,
                "Mes ordenado, sin sorpresas.",
                "Anotar los gastos el mismo día.",
                "Reducir las compras con tarjeta.",
                "El viaje avanza según lo previsto.",
            ),
        ):
            period = self._current.shift(offset)
            self._services.reviews.save(
                period,
                ReviewInput(period.end, f"{summary} (demo)", worked, improve, savings),
            )


def _load_volume(uow: SqlAlchemyUnitOfWork, session: Session, today: date, movements: int) -> None:
    """Add many movements to an account of their own, to measure the performance."""
    services = AppServices.build(lambda: _JoinedTransaction(uow), None)
    services.categories.apply_base_seed()
    categories = [category.id for category in services.categories.list_all()]
    first_day = today - timedelta(days=3 * 365)
    account_id = _save_account(
        uow, VOLUME, AccountType.CHECKING, CurrencyUnit.CLP, 1_000_000, first_day
    )
    for start in range(0, movements, CHUNK):
        rows = []
        for number in range(start, min(start + CHUNK, movements)):
            is_income = number % 10 == 0
            rows.append(
                {
                    "account_id": account_id,
                    "kind": MovementKind.INCOME if is_income else MovementKind.EXPENSE,
                    "direction": MovementDirection.INFLOW
                    if is_income
                    else MovementDirection.OUTFLOW,
                    "amount": Decimal(45_000 if is_income else 1_000 + number * 37 % 8_000),
                    "currency": CurrencyUnit.CLP,
                    "occurred_on": first_day + timedelta(days=number % (3 * 365)),
                    "description": f"Movimiento de volumen {number} (demo)",
                    "category_id": None if is_income else categories[number % len(categories)],
                }
            )
        session.execute(insert(DBMovement), rows)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Carga datos ficticios en una base vacía terminada en _dev o _demo."
    )
    parser.add_argument(
        "--database-url", help="Base de destino. Por defecto, MONEY_CONSOLE_DATABASE_URL."
    )
    parser.add_argument("--confirm", action="store_true", help="Necesario para escribir datos.")
    parser.add_argument(
        "--extra-movements",
        type=int,
        default=0,
        metavar="N",
        help="Agrega N movimientos en una cuenta aparte para medir el rendimiento.",
    )
    args = parser.parse_args(argv)
    engine = create_engine_from_url(args.database_url or require_database_url(load_settings()))
    try:
        if not args.confirm:
            print(
                f"Se cargarían datos ficticios en «{engine.url.database}». "
                "Agrega --confirm para hacerlo."
            )
            return 2
        diagnostics = check_database_diagnostics(
            engine,
            script_location=resolve_alembic_script_location(),
            check_users=False,  # The demo data only needs the tables of the finances.
        )
        if not diagnostics.available or diagnostics.pending_migrations:
            print(f"{diagnostics.message} No se cargó nada.", file=sys.stderr)
            return 1
        result = load_demo(engine, extra_movements=args.extra_movements)
    except ApplicationError as exc:
        print(exc, file=sys.stderr)
        return 1
    finally:
        engine.dispose()
    print(
        "Datos de demostración cargados."
        if result.loaded
        else "Los datos de demostración ya estaban cargados."
    )
    if result.extra_movements:
        print(f"Movimientos de volumen agregados: {result.extra_movements}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
