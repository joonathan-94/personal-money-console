"""What the user has done, from the newest to the oldest."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from money_console.application.ports import ActivityFilter, ActivityRecord, UnitOfWorkFactory
from money_console.domain.enums import AuditAction

ACTIVITY_PAGE = 100


@dataclass(frozen=True, slots=True)
class ActivityPage:
    records: tuple[ActivityRecord, ...]
    offset: int
    has_more: bool


class ActivityService:
    def __init__(self, uow_factory: UnitOfWorkFactory) -> None:
        self._uow_factory = uow_factory

    def list_page(self, criteria: ActivityFilter, *, offset: int = 0) -> ActivityPage:
        # One more than what fits tells if there is another page, without counting them all.
        with self._uow_factory() as uow:
            found = uow.activity.search(criteria, limit=ACTIVITY_PAGE + 1, offset=offset)
        return ActivityPage(tuple(found[:ACTIVITY_PAGE]), offset, len(found) > ACTIVITY_PAGE)

    def count_by_action(self, criteria: ActivityFilter) -> Mapping[AuditAction, int]:
        """Count what a filter finds, for each action and not only for the ones it asks for."""
        with self._uow_factory() as uow:
            return uow.activity.count_by_action(criteria)
