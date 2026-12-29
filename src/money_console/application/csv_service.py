from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Collection, Iterable, Iterator, Sequence
from dataclasses import dataclass, field
from decimal import Decimal
from enum import StrEnum
from uuid import UUID, uuid4

from money_console.application.checks import check_date, check_text
from money_console.application.csv_text import (
    CellError,
    Row,
    escape_text,
    format_number,
    join_list,
    read_table,
    write_table,
)
from money_console.application.errors import ImportValidationError, ValidationError
from money_console.application.labels import (
    ACCOUNT_TYPE_LABELS,
    KAKEIBO_GROUP_LABELS,
    MOVEMENT_KIND_LABELS,
)
from money_console.application.ports import MovementRow, UnitOfWork, UnitOfWorkFactory
from money_console.domain.account import Account
from money_console.domain.category import Category
from money_console.domain.enums import (
    AccountNature,
    AccountType,
    AuditAction,
    CurrencyUnit,
    DomainError,
    MovementDirection,
    MovementKind,
)
from money_console.domain.money import Money
from money_console.domain.movement import Movement
from money_console.domain.tag import Tag


class CsvKind(StrEnum):
    MOVEMENTS = "movimientos"
    ACCOUNTS = "cuentas"
    CATEGORIES = "categorias"


# Required and optional columns; together they are the header of the exported files.
COLUMNS: dict[CsvKind, tuple[tuple[str, ...], tuple[str, ...]]] = {
    CsvKind.ACCOUNTS: (
        ("nombre", "tipo", "moneda", "saldo_inicial", "fecha_saldo_inicial"),
        ("naturaleza", "activa", "uuid"),
    ),
    CsvKind.CATEGORIES: (("nombre", "grupo"), ("activa", "uuid")),
    CsvKind.MOVEMENTS: (
        ("fecha", "tipo", "cuenta", "monto"),
        (
            "moneda",
            "sentido",
            "categoria",
            "etiquetas",
            "descripcion",
            "cuotas",
            "uuid",
            "cuenta_uuid",
            "categoria_uuid",
        ),
    ),
}
NATURE_LABELS = {AccountNature.ASSET: "Activo", AccountNature.LIABILITY: "Pasivo"}
DIRECTION_LABELS = {MovementDirection.INFLOW: "Entrada", MovementDirection.OUTFLOW: "Salida"}
CURRENCY_CODES = {unit: unit.value for unit in CurrencyUnit}
TRANSFER_KINDS = (MovementKind.TRANSFER_OUT, MovementKind.TRANSFER_IN)


@dataclass(frozen=True, slots=True)
class RowIssue:
    """A row left out: `is_error` blocks the import, otherwise the row is just skipped."""

    row: int
    message: str
    is_error: bool


@dataclass(frozen=True, slots=True)
class ImportSummary:
    kind: CsvKind
    new: int
    issues: tuple[RowIssue, ...]

    @property
    def errors(self) -> int:
        return sum(issue.is_error for issue in self.issues)

    @property
    def skipped(self) -> int:
        return len(self.issues) - self.errors


class _SkippedRow(Exception):  # noqa: N818
    """The row already exists or cannot come from a CSV, which is not a mistake."""


@dataclass(slots=True)
class _Plan[T]:
    entities: list[T] = field(default_factory=list)
    issues: list[RowIssue] = field(default_factory=list)

    def summary(self, kind: CsvKind) -> ImportSummary:
        return ImportSummary(kind, len(self.entities), tuple(self.issues))


class CsvService:
    """Exchange of accounts, categories and movements. Importing never edits what exists."""

    def __init__(self, uow_factory: UnitOfWorkFactory) -> None:
        self._uow_factory = uow_factory

    def export(self, kind: CsvKind) -> Iterator[str]:
        """Yield the text of the file in pieces."""
        exporters: dict[CsvKind, Callable[[UnitOfWork], Iterable[dict[str, str]]]] = {
            CsvKind.ACCOUNTS: _export_accounts,
            CsvKind.CATEGORIES: _export_categories,
            CsvKind.MOVEMENTS: _export_movements,
        }
        required, optional = COLUMNS[kind]
        header = (*required, *optional)
        with self._uow_factory() as uow:
            yield from write_table(
                header, ([row[column] for column in header] for row in exporters[kind](uow))
            )

    def preview(self, kind: CsvKind, text: str) -> ImportSummary:
        """Validate the whole file without writing anything."""
        rows = read_table(text, *COLUMNS[kind])
        with self._uow_factory() as uow:
            return _plan(uow, kind, rows).summary(kind)

    def import_text(self, kind: CsvKind, text: str) -> ImportSummary:
        """Import the new rows in one transaction, or nothing when any row has errors."""
        rows = read_table(text, *COLUMNS[kind])
        with self._uow_factory() as uow:
            # Planned again because the data may have changed since the preview.
            plan = _plan(uow, kind, rows)
            summary = plan.summary(kind)
            if summary.errors:
                raise ImportValidationError(
                    f"El archivo tiene {summary.errors} filas con errores. No se importó nada."
                )
            if kind is CsvKind.MOVEMENTS:
                uow.movements.add_many(plan.entities, audit_action=AuditAction.IMPORT)
            else:
                repository = uow.accounts if kind is CsvKind.ACCOUNTS else uow.categories
                for entity in plan.entities:
                    repository.save(entity, audit_action=AuditAction.IMPORT)
            uow.commit()
        return summary


def _export_accounts(uow: UnitOfWork) -> Iterable[dict[str, str]]:
    for account in uow.accounts.list_all():
        yield {
            "nombre": escape_text(account.name),
            "tipo": ACCOUNT_TYPE_LABELS[account.account_type],
            "moneda": account.currency.value,
            "saldo_inicial": format_number(account.initial_balance.amount),
            "fecha_saldo_inicial": account.initial_balance_date.isoformat(),
            "naturaleza": NATURE_LABELS[account.nature],
            "activa": "sí" if account.is_active else "no",
            "uuid": str(account.uuid),
        }


def _export_categories(uow: UnitOfWork) -> Iterable[dict[str, str]]:
    for category in uow.categories.list_all():
        yield {
            "nombre": escape_text(category.name),
            "grupo": KAKEIBO_GROUP_LABELS[category.kakeibo_group],
            "activa": "sí" if category.is_active else "no",
            "uuid": str(category.uuid),
        }


def _export_movements(uow: UnitOfWork) -> Iterable[dict[str, str]]:
    # The cells that repeat in many rows are written once.
    accounts = {a.id: (escape_text(a.name), str(a.uuid)) for a in uow.accounts.list_all()}
    categories = {c.id: (escape_text(c.name), str(c.uuid)) for c in uow.categories.list_all()}
    tags = {tag.id: tag.name for tag in uow.tags.list_all()}
    tag_cells = {
        movement_id: escape_text(join_list(sorted(tags[tag_id] for tag_id in tag_ids)))
        for movement_id, tag_ids in uow.movements.tag_ids_by_movement().items()
    }
    for movement in uow.movements.iter_rows():
        account_name, account_uuid = accounts[movement.account_id]
        category_name, category_uuid = categories.get(movement.category_id, ("", ""))
        yield {
            "fecha": movement.occurred_on.isoformat(),
            "tipo": MOVEMENT_KIND_LABELS[movement.kind],
            "cuenta": account_name,
            "monto": format_number(movement.amount),
            "moneda": movement.currency.value,
            "sentido": DIRECTION_LABELS[movement.direction],
            "categoria": category_name,
            "etiquetas": tag_cells.get(movement.id, ""),
            "descripcion": escape_text(movement.description or ""),
            "cuotas": str(movement.installments or ""),
            "uuid": str(movement.uuid),
            "cuenta_uuid": account_uuid,
            "categoria_uuid": category_uuid,
        }


def _plan(uow: UnitOfWork, kind: CsvKind, rows: Sequence[Row]) -> _Plan:
    planners = {
        CsvKind.ACCOUNTS: _plan_accounts,
        CsvKind.CATEGORIES: _plan_categories,
        CsvKind.MOVEMENTS: _plan_movements,
    }
    build = planners[kind](uow)
    plan = _Plan()
    seen: dict[UUID, int] = {}
    for row in rows:
        try:
            uuid = row.uuid("uuid")
            if uuid in seen:
                raise CellError(f"El uuid está repetido: ya aparece en la fila {seen[uuid]}.")
            if uuid is not None:
                seen[uuid] = row.number
            plan.entities.append(build(row, uuid))
        except _SkippedRow as exc:
            plan.issues.append(RowIssue(row.number, str(exc), is_error=False))
        except (CellError, DomainError, ValidationError) as exc:
            plan.issues.append(RowIssue(row.number, str(exc), is_error=True))
    return plan


def _new_names(existing: Collection[Account | Category], noun: str) -> Callable[[Row, str], None]:
    """Return a check that skips the names in use and rejects the ones repeated in the file."""
    used = {entity.name.casefold() for entity in existing}
    in_file: dict[str, int] = {}

    def check(row: Row, name: str) -> None:
        key = name.casefold()
        if key in used:
            raise _SkippedRow(f"Ya existe {noun} «{name}».")
        if key in in_file:
            raise CellError(f"«{name}» está repetido: ya aparece en la fila {in_file[key]}.")
        in_file[key] = row.number

    return check


def _plan_accounts(uow: UnitOfWork) -> Callable[[Row, UUID | None], Account]:
    existing = uow.accounts.list_all()
    uuids = {account.uuid for account in existing}
    check_name = _new_names(existing, "la cuenta")

    def build(row: Row, uuid: UUID | None) -> Account:
        if uuid in uuids:
            raise _SkippedRow("La cuenta ya existe.")
        account_type = row.choice("tipo", ACCOUNT_TYPE_LABELS)
        if row.text("naturaleza"):
            nature = row.choice("naturaleza", NATURE_LABELS)
        elif account_type is AccountType.OTHER:
            raise CellError("Indica en «naturaleza» si la cuenta es Activo o Pasivo.")
        else:
            is_credit = account_type is AccountType.CREDIT
            nature = AccountNature.LIABILITY if is_credit else AccountNature.ASSET
        currency = row.choice("moneda", CURRENCY_CODES)
        account = Account(
            name=row.required("nombre"),
            account_type=account_type,
            nature=nature,
            currency=currency,
            initial_balance=Money(row.number_value("saldo_inicial"), currency),
            initial_balance_date=row.date("fecha_saldo_inicial"),
            is_active=row.flag("activa"),
            uuid=uuid or uuid4(),
        )
        check_date(account.initial_balance_date)
        check_name(row, account.name)
        return account

    return build


def _plan_categories(uow: UnitOfWork) -> Callable[[Row, UUID | None], Category]:
    existing = uow.categories.list_all()
    uuids = {category.uuid for category in existing}
    check_name = _new_names(existing, "la categoría")

    def build(row: Row, uuid: UUID | None) -> Category:
        if uuid in uuids:
            raise _SkippedRow("La categoría ya existe.")
        category = Category(
            name=row.required("nombre"),
            kakeibo_group=row.choice("grupo", KAKEIBO_GROUP_LABELS),
            is_active=row.flag("activa"),
            uuid=uuid or uuid4(),
        )
        check_name(row, category.name)
        return category

    return build


def _resolve[T: (Account, Category)](
    row: Row, column: str, noun: str, entities: Sequence[T]
) -> T | None:
    """Find a reference by UUID or, when it is unknown here, by its name."""
    uuid, name = row.uuid(f"{column}_uuid"), row.text(column)
    if uuid is None and not name:
        return None
    matches = [entity for entity in entities if entity.uuid == uuid] or [
        entity for entity in entities if entity.name.casefold() == name.casefold()
    ]
    if not matches:
        raise CellError(f"No existe {noun} «{name or uuid}». Créala o impórtala primero.")
    if len(matches) > 1:
        raise CellError(f"Hay más de una cuenta «{name}». Indica cuál es en «{column}_uuid».")
    if not matches[0].is_active:
        raise CellError(f"{noun.capitalize()} «{matches[0].name}» está inactiva. Reactívala.")
    return matches[0]


def _plan_movements(
    uow: UnitOfWork,
) -> Callable[[Row, UUID | None], tuple[Movement, frozenset[int]]]:
    accounts, categories = uow.accounts.list_all(), uow.categories.list_all()
    tags = {tag.name.casefold(): tag for tag in uow.tags.list_all()}
    stored = {row.uuid: row for row in uow.movements.iter_rows(include_deleted=True)}
    # Two equal purchases on the same day are legitimate, so each stored movement
    # accounts for a single row of the file.
    pending = Counter(_content(row, row.amount) for row in stored.values() if not row.is_deleted)

    def build(row: Row, uuid: UUID | None) -> tuple[Movement, frozenset[int]]:
        if uuid in stored:
            pending[_content(stored[uuid], stored[uuid].amount)] -= 1
            state = "está eliminado" if stored[uuid].is_deleted else "ya existe"
            raise _SkippedRow(f"El movimiento {state}.")
        kind = row.choice("tipo", MOVEMENT_KIND_LABELS)
        if kind in TRANSFER_KINDS:
            raise _SkippedRow(
                "Las transferencias no se importan desde CSV. Regístrala en la aplicación "
                "o usa un respaldo completo."
            )
        account = _resolve(row, "cuenta", "la cuenta", accounts)
        if account is None:
            raise CellError("Falta el valor de «cuenta».")
        if row.text("moneda") and row.choice("moneda", CURRENCY_CODES) is not account.currency:
            raise CellError(f"La cuenta «{account.name}» usa {account.currency.value}.")
        if kind is MovementKind.INCOME and account.nature is not AccountNature.ASSET:
            raise CellError(
                "Los ingresos solo se registran en cuentas con dinero tuyo, no en deudas."
            )
        category = _resolve(row, "categoria", "la categoría", categories)
        if category is not None and kind is not MovementKind.EXPENSE:
            raise CellError("Solo los gastos llevan categoría.")
        movement = Movement(
            account_id=account.id,
            kind=kind,
            direction=_direction(row, kind),
            amount=Money(row.number_value("monto"), account.currency),
            occurred_on=row.date("fecha"),
            description=row.text("descripcion") or None,
            category_id=category.id if category else None,
            installments=_installments(row, account),
            uuid=uuid or uuid4(),
        )
        check_date(movement.occurred_on)
        check_text(movement.description)
        tag_ids = frozenset(_find_tag(tags, name).id for name in row.list("etiquetas"))
        content = _content(movement, movement.amount.amount)
        if uuid is None and pending[content] > 0:
            pending[content] -= 1
            raise _SkippedRow("Ya existe un movimiento igual.")
        return movement, tag_ids

    return build


def _content(movement: Movement | MovementRow, amount: Decimal) -> tuple[object, ...]:
    """Return what makes two movements equal; the account sets the currency."""
    return (
        movement.occurred_on,
        movement.account_id,
        movement.kind,
        movement.direction,
        amount,
        movement.category_id,
        (movement.description or "").casefold(),
    )


def _direction(row: Row, kind: MovementKind) -> MovementDirection:
    fixed = {
        MovementKind.INCOME: MovementDirection.INFLOW,
        MovementKind.EXPENSE: MovementDirection.OUTFLOW,
    }.get(kind)
    if not row.text("sentido"):
        if fixed is None:
            raise CellError("Indica en «sentido» si el ajuste es Entrada o Salida.")
        return fixed
    direction = row.choice("sentido", DIRECTION_LABELS)
    if fixed not in (None, direction):
        raise CellError(f"El sentido de un movimiento «{MOVEMENT_KIND_LABELS[kind]}» no coincide.")
    return direction


def _installments(row: Row, account: Account) -> int | None:
    if not row.text("cuotas"):
        return None
    if account.account_type is not AccountType.CREDIT:
        raise CellError("Las cuotas solo se usan en compras con tarjeta de crédito.")
    count = row.number_value("cuotas")
    if count != count.to_integral_value():
        raise CellError("«cuotas» debe ser un número entero.")
    return None if count == 1 else int(count)


def _find_tag(tags: dict[str, Tag], name: str) -> Tag:
    tag = tags.get(name.casefold())
    if tag is None:
        raise CellError(f"No existe la etiqueta «{name}». Créala primero.")
    if not tag.is_active:
        raise CellError(f"La etiqueta «{tag.name}» está inactiva. Reactívala.")
    return tag
