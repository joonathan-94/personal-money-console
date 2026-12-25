"""Immutable data returned by use cases, safe to hand over between threads."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal

from money_console.domain.account import Account
from money_console.domain.category import Category
from money_console.domain.enums import (
    AccountNature,
    AccountType,
    CurrencyUnit,
    KakeiboGroup,
    MovementDirection,
    MovementKind,
)
from money_console.domain.exchange_rate import ExchangeRate
from money_console.domain.money import Money
from money_console.domain.rate_snapshot import RateSnapshot
from money_console.domain.tag import Tag


@dataclass(frozen=True, slots=True)
class AccountDTO:
    id: int
    name: str
    account_type: AccountType
    nature: AccountNature
    currency: CurrencyUnit
    initial_balance: Money
    initial_balance_date: date
    balance: Money
    is_active: bool

    @classmethod
    def from_entity(cls, account: Account, net_total: Decimal) -> AccountDTO:
        return cls(
            id=account.id,
            name=account.name,
            account_type=account.account_type,
            nature=account.nature,
            currency=account.currency,
            initial_balance=account.initial_balance,
            initial_balance_date=account.initial_balance_date,
            balance=account.initial_balance + Money(net_total, account.currency),
            is_active=account.is_active,
        )


@dataclass(frozen=True, slots=True)
class CategoryDTO:
    id: int
    name: str
    kakeibo_group: KakeiboGroup
    is_active: bool

    @classmethod
    def from_entity(cls, category: Category) -> CategoryDTO:
        return cls(category.id, category.name, category.kakeibo_group, category.is_active)


@dataclass(frozen=True, slots=True)
class TagDTO:
    id: int
    name: str
    is_active: bool

    @classmethod
    def from_entity(cls, tag: Tag) -> TagDTO:
        return cls(tag.id, tag.name, tag.is_active)


@dataclass(frozen=True, slots=True)
class ExchangeRateDTO:
    id: int
    rate_type: CurrencyUnit
    value_clp: Decimal
    effective_date: date
    fetched_at: datetime
    source: str
    is_manual: bool

    @classmethod
    def from_entity(cls, rate: ExchangeRate) -> ExchangeRateDTO:
        return cls(
            id=rate.id,
            rate_type=rate.rate_type,
            value_clp=rate.value_clp,
            effective_date=rate.effective_date,
            fetched_at=rate.fetched_at,
            source=rate.source,
            is_manual=rate.is_manual,
        )


@dataclass(frozen=True, slots=True)
class ConversionDTO:
    original: Money
    converted: Money
    rate: RateSnapshot


@dataclass(frozen=True, slots=True)
class MovementDTO:
    id: int
    account_id: int
    account_name: str
    kind: MovementKind
    direction: MovementDirection
    amount: Money
    occurred_on: date
    description: str | None
    category_id: int | None
    category_name: str | None
    kakeibo_group: KakeiboGroup | None
    tags: tuple[TagDTO, ...]
    exchange_rate_id: int | None
    is_deleted: bool
    transfer_id: int | None = None
    is_transfer_fee: bool = False
    counterpart_account_name: str | None = None


@dataclass(frozen=True, slots=True)
class TransferDTO:
    id: int
    from_account_id: int
    from_account_name: str
    to_account_id: int
    to_account_name: str
    source_amount: Money
    destination_amount: Money
    occurred_on: date
    description: str | None
    rate: RateSnapshot | None
    is_received_calculated: bool
    fee_amount: Money | None
    fee_category_id: int | None
    is_deleted: bool


@dataclass(frozen=True, slots=True)
class TransferQuote:
    received: Money
    rate: RateSnapshot | None


@dataclass(frozen=True, slots=True)
class MovementPage:
    items: tuple[MovementDTO, ...]
    total: int
