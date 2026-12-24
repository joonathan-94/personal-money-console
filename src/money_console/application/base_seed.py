from __future__ import annotations

from dataclasses import dataclass

from money_console.domain.enums import KakeiboGroup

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


@dataclass(frozen=True, slots=True)
class SeedResult:
    created: int
    existing: int
