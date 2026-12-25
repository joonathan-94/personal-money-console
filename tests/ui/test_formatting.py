from __future__ import annotations

from decimal import Decimal

import pytest

from money_console.application.errors import ConflictError
from money_console.presentation.errors import error_message
from money_console.presentation.formatting import InputError, format_decimal, parse_decimal


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("15000", "15000"),
        ("$ 1.234.567", "1234567"),
        ("USD 1.234,56", "1234.56"),
        ("-0,5", "-0.5"),
    ],
)
def test_parse_decimal(text: str, expected: str) -> None:
    assert parse_decimal(text) == Decimal(expected)


@pytest.mark.parametrize("text", ["", "abc", "10.50", "1,2,3", "1.23.456", "1e5"])
def test_parse_decimal_rejects_ambiguous_text(text: str) -> None:
    with pytest.raises(InputError):
        parse_decimal(text)


def test_format_decimal() -> None:
    assert format_decimal(Decimal("1234567.5000"), 2) == "1.234.567,50"
    assert format_decimal(Decimal("-1000")) == "-1.000"
    assert parse_decimal(format_decimal(Decimal("38000.123456"))) == Decimal("38000.123456")


def test_unexpected_errors_do_not_leak_details(caplog) -> None:
    assert error_message(ConflictError("Ya existe")) == "Ya existe"
    message = error_message(RuntimeError("sueldo 950000"))
    assert "950000" not in message + caplog.text
    assert "RuntimeError" in caplog.text
