from __future__ import annotations

from dataclasses import replace

from money_console.application.dto import TagDTO
from money_console.application.errors import ConflictError, NotFoundError
from money_console.application.ports import UnitOfWork, UnitOfWorkFactory
from money_console.domain.enums import AuditAction
from money_console.domain.tag import Tag


class TagService:
    def __init__(self, uow_factory: UnitOfWorkFactory) -> None:
        self._uow_factory = uow_factory

    def create(self, name: str) -> TagDTO:
        tag = Tag(name=name)
        with self._uow_factory() as uow:
            self._require_unique_name(uow, tag)
            return self._save(uow, tag)

    def rename(self, tag_id: int, name: str) -> TagDTO:
        with self._uow_factory() as uow:
            tag = replace(self._get(uow, tag_id), name=name)
            self._require_unique_name(uow, tag)
            return self._save(uow, tag)

    def deactivate(self, tag_id: int) -> TagDTO:
        return self._set_active(tag_id, active=False)

    def reactivate(self, tag_id: int) -> TagDTO:
        return self._set_active(tag_id, active=True)

    def list_all(self, *, active_only: bool = False) -> tuple[TagDTO, ...]:
        with self._uow_factory() as uow:
            return tuple(
                TagDTO.from_entity(tag) for tag in uow.tags.list_all(active_only=active_only)
            )

    def _set_active(self, tag_id: int, *, active: bool) -> TagDTO:
        with self._uow_factory() as uow:
            tag = self._get(uow, tag_id)
            if tag.is_active is active:
                return TagDTO.from_entity(tag)
            if active:
                tag.activate()
            else:
                tag.deactivate()
            action = AuditAction.RESTORE if active else AuditAction.DEACTIVATE
            return self._save(uow, tag, action)

    @staticmethod
    def _save(uow: UnitOfWork, tag: Tag, action: AuditAction | None = None) -> TagDTO:
        saved = uow.tags.save(tag, audit_action=action)
        uow.commit()
        return TagDTO.from_entity(saved)

    @staticmethod
    def _get(uow: UnitOfWork, tag_id: int) -> Tag:
        tag = uow.tags.get_by_id(tag_id)
        if tag is None:
            raise NotFoundError(f"La etiqueta {tag_id} no existe.")
        return tag

    @staticmethod
    def _require_unique_name(uow: UnitOfWork, tag: Tag) -> None:
        existing = uow.tags.get_by_name(tag.name)
        if existing is not None and existing.id != tag.id:
            raise ConflictError(
                f"Ya existe la etiqueta '{existing.name}'. Usa otro nombre o reactívala."
            )
