from __future__ import annotations

from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Protocol

from money_console.domain.account import Account
from money_console.domain.category import Category
from money_console.domain.enums import AuditAction, CurrencyUnit, KakeiboGroup, MovementKind
from money_console.domain.exchange_rate import ExchangeRate
from money_console.domain.movement import Movement
from money_console.domain.tag import Tag
from money_console.domain.transfer import Transfer


@dataclass(frozen=True, slots=True)
class MovementFilter:
    """Combinable movement search criteria; unset fields do not filter."""

    account_id: int | None = None
    kind: MovementKind | None = None
    category_id: int | None = None
    kakeibo_group: KakeiboGroup | None = None
    start_date: date | None = None
    end_date: date | None = None
    search_text: str | None = None
    min_amount: Decimal | None = None
    max_amount: Decimal | None = None
    include_deleted: bool = False


class AccountRepositoryPort(Protocol):
    def save(self, account: Account, *, audit_action: AuditAction | None = None) -> Account: ...

    def get_by_id(self, account_id: int) -> Account | None: ...

    def list_all(self, *, active_only: bool = False) -> Sequence[Account]: ...


class CategoryRepositoryPort(Protocol):
    def save(self, category: Category, *, audit_action: AuditAction | None = None) -> Category: ...

    def get_by_id(self, category_id: int) -> Category | None: ...

    def get_by_name(self, name: str) -> Category | None: ...

    def list_all(self, *, active_only: bool = False) -> Sequence[Category]: ...


class TagRepositoryPort(Protocol):
    def save(self, tag: Tag, *, audit_action: AuditAction | None = None) -> Tag: ...

    def get_by_id(self, tag_id: int) -> Tag | None: ...

    def get_by_name(self, name: str) -> Tag | None: ...

    def list_all(self, *, active_only: bool = False) -> Sequence[Tag]: ...


class ExchangeRateRepositoryPort(Protocol):
    def save(self, rate: ExchangeRate) -> ExchangeRate: ...

    def get_by_id(self, rate_id: int) -> ExchangeRate | None: ...

    def get_effective_rate(
        self, rate_type: CurrencyUnit, target_date: date
    ) -> ExchangeRate | None: ...

    def list_all(self, *, rate_type: CurrencyUnit | None = None) -> Sequence[ExchangeRate]: ...


class MovementRepositoryPort(Protocol):
    def save(self, movement: Movement, *, audit_action: AuditAction | None = None) -> Movement: ...

    def get_by_id(self, movement_id: int) -> Movement | None: ...

    def search(
        self, criteria: MovementFilter, *, limit: int | None = None, offset: int = 0
    ) -> Sequence[Movement]: ...

    def count(self, criteria: MovementFilter) -> int: ...

    def list_by_transfer(self, transfer_id: int) -> Sequence[Movement]:
        """Return the legs and every fee of a transfer, including deleted ones."""
        ...

    def exists_for_account(self, account_id: int) -> bool:
        """Tell whether the account has any movement, including deleted ones."""
        ...

    def net_totals_by_account(self) -> Mapping[int, Decimal]:
        """Return inflows minus outflows per account, ignoring deleted movements."""
        ...

    def set_tags(self, movement_id: int, tag_ids: Collection[int]) -> None:
        """Replace the tags assigned to a movement."""
        ...

    def tag_ids_by_movement(
        self, movement_ids: Collection[int]
    ) -> Mapping[int, frozenset[int]]: ...


class TransferRepositoryPort(Protocol):
    def save(self, transfer: Transfer, *, audit_action: AuditAction | None = None) -> Transfer: ...

    def get_by_id(self, transfer_id: int) -> Transfer | None: ...

    def get_many(self, transfer_ids: Collection[int]) -> Mapping[int, Transfer]: ...
