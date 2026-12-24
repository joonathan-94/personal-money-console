from __future__ import annotations

import pytest

from money_console.application import AppServices
from tests.unit.application.fakes import FakeUnitOfWork


@pytest.fixture
def uow() -> FakeUnitOfWork:
    return FakeUnitOfWork()


@pytest.fixture
def services(uow: FakeUnitOfWork) -> AppServices:
    return AppServices.build(lambda: uow, rate_provider=None)
