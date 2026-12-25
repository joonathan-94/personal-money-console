from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from uuid import UUID, uuid4

from money_console.domain.enums import DomainError
from money_console.domain.period import Period

REVIEW_FIELDS = ("summary", "what_worked", "what_to_improve", "savings_reflection")


class KakeiboReviewValidationError(DomainError):
    """Raised when a KakeiboReview validation rule fails."""


@dataclass(slots=True)
class KakeiboReview:
    """Written reflection about a month. There is at most one per period."""

    period: Period
    reviewed_on: date
    summary: str = ""
    what_worked: str = ""
    what_to_improve: str = ""
    savings_reflection: str = ""
    id: int | None = None
    uuid: UUID = field(default_factory=uuid4)
    created_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    updated_at: datetime = field(default_factory=lambda: datetime.now(UTC))

    def __post_init__(self) -> None:
        for name in REVIEW_FIELDS:
            setattr(self, name, getattr(self, name).strip())
        if not any(getattr(self, name) for name in REVIEW_FIELDS):
            raise KakeiboReviewValidationError("Responde al menos una pregunta.")
        if self.reviewed_on < self.period.start:
            raise KakeiboReviewValidationError(
                "La fecha de la revisión no puede ser anterior al mes revisado."
            )
