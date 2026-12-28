from __future__ import annotations

from datetime import date
from decimal import Decimal

from money_console.application import AccountInput
from money_console.domain.enums import AccountType, CurrencyUnit
from money_console.presentation.movements_page import MovementsPage
from money_console.presentation.widgets import ChoiceBox


def test_new_choices_keep_the_value_without_signals(qtbot) -> None:
    box = ChoiceBox({None: "Todas", 1: "Uno"})
    qtbot.addWidget(box)
    box.set_value(1)
    changes = []
    box.currentIndexChanged.connect(changes.append)
    box.set_choices({None: "Todas", 2: "Dos", 1: "Uno"})
    assert (box.value(), box.currentText(), changes) == (1, "Uno", [])
    box.set_choices({None: "Todas", 2: "Dos"})
    assert (box.value(), changes) == (None, [])


def test_filtering_by_account_queries_once(window, context, settle, qtbot, monkeypatch) -> None:
    """Refreshing the filter with each result used to start the same query again."""
    account = context.services.accounts.create(
        AccountInput("Caja", AccountType.CASH, CurrencyUnit.CLP, Decimal(0), date(2026, 1, 1))
    )
    page = window.page(MovementsPage)
    window.open_section(page.title)
    settle()
    service = type(context.services.movements)
    original, searches = service.search, []

    def search(self, *args, **kwargs):
        searches.append(args)
        return original(self, *args, **kwargs)

    monkeypatch.setattr(service, "search", search)
    page.account_filter.set_value(account.id)
    settle()
    qtbot.wait(100)
    assert len(searches) == 1
