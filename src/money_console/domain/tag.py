from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime
from uuid import UUID, uuid4

from money_console.domain.enums import DomainError


class TagValidationError(DomainError):
    """Raised when a Tag validation rule fails."""


@dataclass(slots=True)
class Tag:
    name: str
    id: int | None = None
    uuid: UUID = field(default_factory=uuid4)
    is_active: bool = True
    created_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    updated_at: datetime = field(default_factory=lambda: datetime.now(UTC))

    def __post_init__(self) -> None:
        self.name = self.name.strip().lower()
        if not self.name:
            raise TagValidationError("El nombre de la etiqueta es obligatorio.")
        if len(self.name) > 60:
            raise TagValidationError("El nombre de la etiqueta admite hasta 60 caracteres.")

    def activate(self) -> None:
        self.is_active = True
        self.updated_at = datetime.now(UTC)

    def deactivate(self) -> None:
        self.is_active = False
        self.updated_at = datetime.now(UTC)
