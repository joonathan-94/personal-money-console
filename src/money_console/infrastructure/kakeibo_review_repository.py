from __future__ import annotations

from collections.abc import Sequence
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from money_console.domain.enums import AuditAction
from money_console.domain.kakeibo_review import REVIEW_FIELDS, KakeiboReview
from money_console.domain.period import Period
from money_console.infrastructure.audit import AuditEvent, record_audit_event
from money_console.infrastructure.models import KakeiboReview as DBReview

_EDITABLE = ("reviewed_on", *REVIEW_FIELDS)


class KakeiboReviewRepository:
    """The audit trail names the answers that changed, never their personal content."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def save(self, review: KakeiboReview) -> KakeiboReview:
        db_review = self._session.get(DBReview, review.id) if review.id else None
        action = AuditAction.UPDATE
        if db_review is None:
            db_review = DBReview(
                uuid=review.uuid, period=str(review.period), created_at=review.created_at
            )
            self._session.add(db_review)
            action = AuditAction.CREATE

        changed = [name for name in _EDITABLE if getattr(db_review, name) != getattr(review, name)]
        for name in changed:
            setattr(db_review, name, getattr(review, name))
        db_review.updated_at = datetime.now(UTC)
        self._session.flush()

        saved = self._to_domain(db_review)
        self._record(saved, action, f" Changed: {', '.join(changed) or 'nothing'}.")
        return saved

    def delete(self, review: KakeiboReview) -> None:
        self._session.delete(self._session.get_one(DBReview, review.id))
        self._session.flush()
        self._record(review, AuditAction.DELETE)

    def get_by_period(self, period: Period) -> KakeiboReview | None:
        db_review = self._session.scalar(select(DBReview).where(DBReview.period == str(period)))
        return self._to_domain(db_review) if db_review else None

    def list_all(self) -> Sequence[KakeiboReview]:
        stmt = select(DBReview).order_by(DBReview.period.desc())
        return [self._to_domain(db) for db in self._session.scalars(stmt)]

    def _record(self, review: KakeiboReview, action: AuditAction, detail: str = "") -> None:
        record_audit_event(
            self._session,
            AuditEvent(
                entity_type="KakeiboReview",
                entity_id=review.id,
                entity_uuid=review.uuid,
                action=action,
                summary=f"{action.value} review of {review.period}.{detail}",
            ),
        )

    @staticmethod
    def _to_domain(db: DBReview) -> KakeiboReview:
        return KakeiboReview(
            id=db.id,
            uuid=db.uuid,
            period=Period.parse(db.period),
            reviewed_on=db.reviewed_on,
            summary=db.summary,
            what_worked=db.what_worked,
            what_to_improve=db.what_to_improve,
            savings_reflection=db.savings_reflection,
            created_at=db.created_at,
            updated_at=db.updated_at,
        )
