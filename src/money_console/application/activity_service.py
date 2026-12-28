"""What the user has done, from the newest to the oldest."""

from __future__ import annotations

from dataclasses import dataclass

from money_console.application.ports import ActivityFilter, ActivityRecord, UnitOfWorkFactory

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
