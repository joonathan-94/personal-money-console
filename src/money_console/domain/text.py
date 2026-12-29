"""How two texts written by a person are compared: case, accents and symbols do not count."""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable

_WORD = re.compile(r"\w+")
# They join words without telling what the text is about.
_CONNECTORS = frozenset(_WORD.findall("a al con de del e el en la las los o para por un una y"))


class _FoldedCharacters(dict[int, str]):
    """Each character as it is compared, worked out the first time it appears."""

    def __missing__(self, code: int) -> str:
        char = chr(code)
        plain = unicodedata.normalize("NFD", char)[0].lower()
        self[code] = folded = plain if len(plain) == 1 else char
        return folded


_FOLDED = _FoldedCharacters()


def fold(text: str) -> str:
    """Ignore case and accents, keeping the length so that positions stay valid."""
    return text.translate(_FOLDED)


def words_of(text: str) -> tuple[str, ...]:
    """Return its words in order, as they are compared."""
    return tuple(_WORD.findall(fold(unicodedata.normalize("NFC", text))))


def meaning_of(words: Iterable[str]) -> frozenset[str]:
    """Keep the words that tell what a text is about, whatever their order."""
    words = frozenset(words)
    return words - _CONNECTORS or words
