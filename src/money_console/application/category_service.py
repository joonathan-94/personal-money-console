from __future__ import annotations

from dataclasses import replace

from money_console.application.base_seed import BASE_CATEGORIES, SeedResult
from money_console.application.dto import CategoryDTO
from money_console.application.errors import ConflictError, NotFoundError
from money_console.application.ports import UnitOfWork, UnitOfWorkFactory
from money_console.domain.category import Category
from money_console.domain.enums import AuditAction, KakeiboGroup


def add_base_categories(uow: UnitOfWork) -> SeedResult:
    created = 0
    for name, group in BASE_CATEGORIES:
        if uow.categories.get_by_name(name) is None:
            uow.categories.save(Category(name=name, kakeibo_group=group))
            created += 1
    return SeedResult(created=created, existing=len(BASE_CATEGORIES) - created)


class CategoryService:
    def __init__(self, uow_factory: UnitOfWorkFactory) -> None:
        self._uow_factory = uow_factory

    def create(self, name: str, kakeibo_group: KakeiboGroup) -> CategoryDTO:
        category = Category(name=name, kakeibo_group=kakeibo_group)
        with self._uow_factory() as uow:
            self._require_unique_name(uow, category)
            return self._save(uow, category)

    def update(self, category_id: int, name: str, kakeibo_group: KakeiboGroup) -> CategoryDTO:
        with self._uow_factory() as uow:
            category = replace(self._get(uow, category_id), name=name, kakeibo_group=kakeibo_group)
            self._require_unique_name(uow, category)
            return self._save(uow, category)

    def deactivate(self, category_id: int) -> CategoryDTO:
        return self._set_active(category_id, active=False)

    def reactivate(self, category_id: int) -> CategoryDTO:
        return self._set_active(category_id, active=True)

    def list_all(self, *, active_only: bool = False) -> tuple[CategoryDTO, ...]:
        with self._uow_factory() as uow:
            return tuple(
                CategoryDTO.from_entity(category)
                for category in uow.categories.list_all(active_only=active_only)
            )

    def apply_base_seed(self) -> SeedResult:
        """Create the suggested categories that do not exist yet, in one transaction."""
        with self._uow_factory() as uow:
            result = add_base_categories(uow)
            uow.commit()
        return result

    def _set_active(self, category_id: int, *, active: bool) -> CategoryDTO:
        with self._uow_factory() as uow:
            category = self._get(uow, category_id)
            if category.is_active is active:
                return CategoryDTO.from_entity(category)
            if active:
                category.activate()
            else:
                category.deactivate()
            action = AuditAction.RESTORE if active else AuditAction.DEACTIVATE
            return self._save(uow, category, action)

    @staticmethod
    def _save(
        uow: UnitOfWork, category: Category, action: AuditAction | None = None
    ) -> CategoryDTO:
        saved = uow.categories.save(category, audit_action=action)
        uow.commit()
        return CategoryDTO.from_entity(saved)

    @staticmethod
    def _get(uow: UnitOfWork, category_id: int) -> Category:
        category = uow.categories.get_by_id(category_id)
        if category is None:
            raise NotFoundError(f"La categoría {category_id} no existe.")
        return category

    @staticmethod
    def _require_unique_name(uow: UnitOfWork, category: Category) -> None:
        existing = uow.categories.get_by_name(category.name)
        if existing is not None and existing.id != category.id:
            raise ConflictError(
                f"Ya existe la categoría '{existing.name}'. Usa otro nombre o reactívala."
            )
