"""Application layer: use cases, ports, and orchestration."""

from __future__ import annotations

from dataclasses import dataclass

from money_console.application.account_service import AccountInput, AccountService
from money_console.application.activity_service import ActivityService
from money_console.application.backup_service import BackupService
from money_console.application.budget_service import BudgetInput, BudgetService
from money_console.application.card_service import CardService
from money_console.application.category_service import CategoryService
from money_console.application.csv_service import CsvService
from money_console.application.dashboard_service import DashboardService
from money_console.application.goal_service import AllocationInput, GoalInput, GoalService
from money_console.application.movement_service import MovementInput, MovementService
from money_console.application.plan_service import PlanInput, PlanService
from money_console.application.ports import RateProvider, UnitOfWorkFactory
from money_console.application.rate_service import RateService
from money_console.application.recurring_service import (
    ConfirmInput,
    RecurringInput,
    RecurringService,
)
from money_console.application.report_service import ReportService
from money_console.application.review_service import ReviewInput, ReviewService
from money_console.application.start_service import StartService
from money_console.application.tag_service import TagService
from money_console.application.transfer_service import TransferInput, TransferService


@dataclass(frozen=True, slots=True)
class AppServices:
    """Every use case available to the presentation layer."""

    accounts: AccountService
    categories: CategoryService
    tags: TagService
    rates: RateService
    movements: MovementService
    transfers: TransferService
    cards: CardService
    budgets: BudgetService
    goals: GoalService
    recurring: RecurringService
    plans: PlanService
    reviews: ReviewService
    dashboard: DashboardService
    reports: ReportService
    csv: CsvService
    backups: BackupService
    activity: ActivityService
    start: StartService

    @classmethod
    def build(
        cls, uow_factory: UnitOfWorkFactory, rate_provider: RateProvider | None
    ) -> AppServices:
        return cls(
            accounts=AccountService(uow_factory),
            categories=CategoryService(uow_factory),
            tags=TagService(uow_factory),
            rates=RateService(uow_factory, rate_provider),
            movements=MovementService(uow_factory),
            transfers=TransferService(uow_factory),
            cards=CardService(uow_factory),
            budgets=BudgetService(uow_factory),
            goals=GoalService(uow_factory),
            recurring=RecurringService(uow_factory),
            plans=PlanService(uow_factory),
            reviews=ReviewService(uow_factory),
            dashboard=DashboardService(uow_factory),
            reports=ReportService(uow_factory),
            csv=CsvService(uow_factory),
            backups=BackupService(uow_factory),
            activity=ActivityService(uow_factory),
            start=StartService(uow_factory),
        )


__all__ = [
    "AccountInput",
    "AccountService",
    "ActivityService",
    "AllocationInput",
    "AppServices",
    "BackupService",
    "BudgetInput",
    "BudgetService",
    "CardService",
    "CategoryService",
    "ConfirmInput",
    "CsvService",
    "DashboardService",
    "GoalInput",
    "GoalService",
    "MovementInput",
    "MovementService",
    "PlanInput",
    "PlanService",
    "RateService",
    "RecurringInput",
    "RecurringService",
    "ReportService",
    "ReviewInput",
    "ReviewService",
    "StartService",
    "TagService",
    "TransferInput",
    "TransferService",
]
