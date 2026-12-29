"""Searches in PostgreSQL as `fold` compares texts: case and accents do not count."""

from __future__ import annotations

from collections import defaultdict

from sqlalchemy import ColumnElement, and_, true

from money_console.domain.text import fold

# The accented letters of western Europe, by the letter that is typed instead of them.
_ACCENTED: defaultdict[str, str] = defaultdict(str)
for _letter in map(chr, range(0xC0, 0x100)):
    if fold(_letter).isascii():
        _ACCENTED[fold(_letter)] += _letter


def _any_form(char: str) -> str:
    """Return the expression that matches a character however it is written.

    Listing the forms costs PostgreSQL much less than removing the accents of every row, and
    does not depend on the language of the database.
    """
    if char.isalnum():
        return f"[{char}{char.upper()}{_ACCENTED.get(char, '')}]"
    return f"\\{char}" if char.isascii() else char


def contains_words(column: ColumnElement[str], text: str) -> ColumnElement[bool]:
    """Look for all the words of a text, or parts of words, in any order."""
    words = fold(text).split()
    return and_(true(), *(column.regexp_match("".join(map(_any_form, w))) for w in words))
