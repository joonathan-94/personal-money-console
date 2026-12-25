from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime
from uuid import UUID, uuid4

from money_console.domain.enums import DomainError, KakeiboGroup


class CategoryValidationError(DomainError):
    """Raised when a Category validation rule fails."""


@dataclass(slots=True)
class Category:
    name: str
    kakeibo_group: KakeiboGroup
    id: int | None = None
    uuid: UUID = field(default_factory=uuid4)
    is_active: bool = True
    created_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    updated_at: datetime = field(default_factory=lambda: datetime.now(UTC))

    def __post_init__(self) -> None:
        self.name = self.name.strip()
        if not self.name:
            raise CategoryValidationError("El nombre de la categoría es obligatorio.")
        if len(self.name) > 80:
            raise CategoryValidationError("El nombre de la categoría admite hasta 80 caracteres.")

        if not isinstance(self.kakeibo_group, KakeiboGroup):
            try:
                object.__setattr__(self, "kakeibo_group", KakeiboGroup(self.kakeibo_group))
            except ValueError as exc:
                raise CategoryValidationError(
                    f"Invalid Kakeibo group: {self.kakeibo_group!r}"
                ) from exc

    def activate(self) -> None:
        self.is_active = True
        self.updated_at = datetime.now(UTC)

    def deactivate(self) -> None:
        self.is_active = False
        self.updated_at = datetime.now(UTC)
