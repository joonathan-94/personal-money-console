from __future__ import annotations

from sqlalchemy.orm import Session

from money_console.domain.category import Category
from money_console.domain.enums import KakeiboGroup
from money_console.infrastructure.category_repository import CategoryRepository

BASE_CATEGORIES: list[tuple[str, KakeiboGroup]] = [
    ("Alimentación", KakeiboGroup.SURVIVAL),
    ("Transporte", KakeiboGroup.SURVIVAL),
    ("Vivienda y servicios básicos", KakeiboGroup.SURVIVAL),
    ("Salud", KakeiboGroup.SURVIVAL),
    ("Ocio", KakeiboGroup.OPTIONAL),
    ("Compras personales", KakeiboGroup.OPTIONAL),
    ("Restaurantes y cafeterías", KakeiboGroup.OPTIONAL),
    ("Libros y educación", KakeiboGroup.CULTURE),
    ("Cursos y desarrollo", KakeiboGroup.CULTURE),
    ("Imprevistos", KakeiboGroup.EXTRA),
    ("Otros", KakeiboGroup.EXTRA),
]


def apply_base_seed(session: Session) -> dict[str, int]:
    category_repo = CategoryRepository(session)
    created_count = 0
    existing_count = 0

    for name, group in BASE_CATEGORIES:
        existing = category_repo.get_by_name(name)
        if existing is None:
            category_repo.save(Category(name=name, kakeibo_group=group))
            created_count += 1
        else:
            existing_count += 1

    session.commit()
    return {"created": created_count, "existing": existing_count}
