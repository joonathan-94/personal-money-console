from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from money_console.application import AccountInput, MovementInput, TransferInput
from money_console.application.csv_service import COLUMNS, CsvKind
from money_console.application.errors import ImportValidationError
from money_console.application.ports import MovementFilter
from money_console.domain.enums import (
    AccountNature,
    AccountType,
    AuditAction,
    CurrencyUnit,
    KakeiboGroup,
    MovementDirection,
    MovementKind,
)

DAY = date(2026, 2, 10)
HEADER = "fecha;tipo;cuenta;monto;categoria;etiquetas;descripcion;sentido\n"


@pytest.fixture
def data(services) -> dict[str, int]:
    def account(name, account_type=AccountType.CASH, currency=CurrencyUnit.CLP) -> int:
        return services.accounts.create(
            AccountInput(name, account_type, currency, Decimal(0), DAY)
        ).id

    return {
        "cash": account("Caja"),
        "card": account("Tarjeta", AccountType.CREDIT),
        "usd": account("Dólares", currency=CurrencyUnit.USD),
        "food": services.categories.create("Comida", KakeiboGroup.SURVIVAL).id,
        "tag": services.tags.create("café, té").id,
    }


def _messages(services, kind: CsvKind, text: str) -> list[tuple[int, bool, str]]:
    summary = services.csv.preview(kind, text)
    return [(issue.row, issue.is_error, issue.message) for issue in summary.issues]


def test_import_accounts_written_by_hand(services, uow) -> None:
    text = (
        "Nombre;Tipo;Moneda;Saldo_Inicial;Fecha_Saldo_Inicial;Activa\n"
        "Banco;cuenta corriente / vista;clp;150000;31-01-2026;\n"
        "\n"
        "Visa;CREDIT;USD;-10,5;2026-01-31;no\n"
    )
    summary = services.csv.import_text(CsvKind.ACCOUNTS, text)
    assert (summary.new, summary.issues) == (2, ())
    bank, visa = services.accounts.list_all()
    assert (bank.name, bank.initial_balance_date, bank.is_active) == (
        "Banco",
        date(2026, 1, 31),
        True,
    )
    assert (visa.nature, visa.balance.amount, visa.is_active) == (
        AccountNature.LIABILITY,
        Decimal("-10.5"),
        False,
    )
    assert uow.accounts.actions == [AuditAction.IMPORT] * 2
    again = services.csv.import_text(CsvKind.ACCOUNTS, text)
    assert (again.new, again.skipped, again.errors) == (0, 2, 0)


def test_one_wrong_row_blocks_the_whole_file(services, uow) -> None:
    text = "nombre;grupo\nCine;Cultura\nRopa;Moda\n;Extra\ncine;Opcional\n"
    issues = _messages(services, CsvKind.CATEGORIES, text)
    assert [(row, is_error) for row, is_error, _ in issues] == [(3, True), (4, True), (5, True)]
    assert "Supervivencia, Opcional, Cultura, Extra" in issues[0][2]
    with pytest.raises(ImportValidationError):
        services.csv.import_text(CsvKind.CATEGORIES, text)
    assert services.categories.list_all() == ()
    assert uow.commits == 0


def test_import_movements(services, data) -> None:
    text = (
        HEADER
        + '2026-02-10;Gasto;caja;1500;COMIDA;"""café, té""";\'-pan;\n'
        + "10/02/2026;Ingreso;Caja;2000;;;Venta;Entrada\n"
        + "2026-02-10;Ajuste;Dólares;0,25;;;;Salida\n"
    )
    assert services.csv.import_text(CsvKind.MOVEMENTS, text).new == 3
    expense, income, adjustment = services.movements.search().items
    assert (expense.amount.amount, expense.category_name, expense.description) == (
        Decimal(1500),
        "Comida",
        "-pan",
    )
    assert [tag.name for tag in expense.tags] == ["café, té"]
    assert income.kind is MovementKind.INCOME
    assert adjustment.direction is MovementDirection.OUTFLOW


@pytest.mark.parametrize(
    ("row", "expected"),
    [
        ("2026-02-30;Gasto;Caja;1;Comida;;;", "fecha válida"),
        ("2026-02-10;Gasto;Caja;1.500;Comida;;;", "separador de miles"),
        ("2026-02-10;Gasto;Caja;1,5;Comida;;;", "0 decimales"),
        ("2026-02-10;Gasto;Caja;0;Comida;;;", "mayor que cero"),
        ("2026-02-10;Gasto;Caja;100000000000000;Comida;;;", "demasiado grande"),
        ("2026-02-10;Gasto;Caja;1;;;;", "requiere una categoría"),
        ("2026-02-10;Gasto;Caja;1;Viajes;;;", "No existe la categoría «Viajes»"),
        ("2026-02-10;Gasto;Banco;1;Comida;;;", "No existe la cuenta «Banco»"),
        ("2026-02-10;Gasto;Caja;1;Comida;nueva;;", "No existe la etiqueta «nueva»"),
        ("2026-02-10;Gasto;Caja;1;Comida;;;Entrada", "no coincide"),
        ("2026-02-10;Ingreso;Caja;1;Comida;;;", "Solo los gastos"),
        ("2026-02-10;Ingreso;Tarjeta;1;;;;", "dinero tuyo"),
        ("2026-02-10;Ajuste;Caja;1;;;;", "Entrada o Salida"),
        (";Gasto;Caja;1;Comida;;;", "Falta el valor de «fecha»"),
    ],
)
def test_wrong_movements(services, data, row, expected) -> None:
    ((number, is_error, message),) = _messages(services, CsvKind.MOVEMENTS, HEADER + row)
    assert (number, is_error) == (2, True)
    assert expected in message


def test_inactive_and_repeated_accounts(services, data) -> None:
    services.accounts.create(
        AccountInput("Caja", AccountType.CASH, CurrencyUnit.CLP, Decimal(0), DAY)
    )
    services.accounts.deactivate(data["usd"])
    rows = "2026-02-10;Ingreso;Caja;1;;;;\n2026-02-10;Ingreso;Dólares;1;;;;\n"
    repeated, inactive = _messages(services, CsvKind.MOVEMENTS, HEADER + rows)
    assert "cuenta_uuid" in repeated[2]
    assert "inactiva" in inactive[2]


def test_equal_rows_count_as_duplicates_only_as_many_times_as_they_exist(services, data) -> None:
    row = "2026-02-10;Gasto;Caja;1000;Comida;;Pan;\n"
    assert services.csv.import_text(CsvKind.MOVEMENTS, HEADER + row * 2).new == 2
    summary = services.csv.import_text(CsvKind.MOVEMENTS, HEADER + row * 3)
    assert (summary.new, summary.skipped) == (1, 2)
    assert services.movements.search().total == 3


def test_exported_movements_are_recognized(services, data) -> None:
    created = services.movements.create(
        MovementInput(
            data["cash"],
            MovementKind.EXPENSE,
            Decimal(1200),
            DAY,
            "=1+1;'\"\nfin",
            data["food"],
            tag_ids=frozenset({data["tag"]}),
        )
    )
    services.transfers.create(
        TransferInput(data["cash"], data["card"], Decimal(500), DAY, "Pago tarjeta")
    )
    text = "".join(services.csv.export(CsvKind.MOVEMENTS))
    assert "\"'=1+1;" in text
    summary = services.csv.import_text(CsvKind.MOVEMENTS, text)
    assert (summary.new, summary.skipped, summary.errors) == (0, 3, 0)

    services.movements.delete(created.id)
    issues = _messages(services, CsvKind.MOVEMENTS, text)
    assert ["eliminado" in message for _, _, message in issues].count(True) == 1


def test_exported_texts_come_back_unchanged(services, data, uow) -> None:
    for description in ("=1+1", "'=x", "'hola", "-pan", 'a;b\n"c"'):
        movement = services.movements.create(
            MovementInput(
                data["cash"], MovementKind.INCOME, Decimal(1), DAY, description=description
            )
        )
        text = "".join(services.csv.export(CsvKind.MOVEMENTS))
        del uow.movements.rows[movement.id]
        assert services.csv.import_text(CsvKind.MOVEMENTS, text).new == 1
        (imported,) = uow.movements.search(MovementFilter())
        assert imported.description == description
        uow.movements.rows.clear()


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("", "Faltan columnas"),
        ("nombre\nCine\n", "Faltan columnas en la primera fila: grupo"),
        ("nombre;grupo;color\n", "Columnas desconocidas: color"),
        ("nombre;grupo;grupo\n", "repetidas"),
        ("nombre;grupo\nCine;Extra;sobra\n", "fila 2 tiene más valores"),
        ('nombre;grupo\n"Cine"x;Extra\n', "comillas"),
        ("nombre;grupo\0\n", "texto"),
    ],
)
def test_files_with_a_wrong_structure(services, text, expected) -> None:
    with pytest.raises(ImportValidationError, match=expected):
        services.csv.preview(CsvKind.CATEGORIES, text)


def test_wrong_and_repeated_uuids(services) -> None:
    uuid = "6f2c1f6e-0d5c-4c39-9a44-3a1f6a3e9f10"
    text = f"nombre,grupo,uuid\nCine,Cultura,{uuid}\nLibros,Cultura,{uuid}\nRopa,Extra,123\n"
    issues = _messages(services, CsvKind.CATEGORIES, text)
    assert [row for row, _, _ in issues] == [3, 4]
    assert "fila 2" in issues[0][2]


@pytest.mark.parametrize("kind", CsvKind)
def test_an_empty_export_is_a_template(services, kind) -> None:
    required, optional = COLUMNS[kind]
    text = "".join(services.csv.export(kind))
    assert text.strip() == ";".join((*required, *optional))
    assert services.csv.preview(kind, text).new == 0
