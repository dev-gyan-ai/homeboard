"""Shared text-input validation: no control characters, NUL or lone surrogates (a 422, never a
500). NUL makes Postgres fail with "invalid byte sequence" and a lone surrogate can't be encoded
as UTF-8, so either would be a 500 if it reached a query.

    Title = Annotated[str, StringConstraints(max_length=200), AfterValidator(single_line())]

`single_line()` and `multi_line()` return validators raising `PydanticCustomError` (default code
`text_invalid`); pass `bidi=True` to reject bidi override/isolate controls too, which make text
display differently from what is stored. `has_forbidden_characters` is the plain predicate, for
values that don't pass through a Pydantic field (a search query).
"""

import unicodedata
from collections.abc import Callable

from pydantic_core import PydanticCustomError

TEXT_INVALID = "text_invalid"
TEXT_INVALID_MESSAGE = "Remove control characters from this text."

# Control characters (Cc, including NUL and the C1 range) and lone surrogates (Cs).
_FORBIDDEN_CATEGORIES = frozenset({"Cc", "Cs"})
_LINE_BREAKS_AND_TABS = frozenset({"\n", "\r", "\t"})
# Bidi embedding/override (U+202A-U+202E) and isolate (U+2066-U+2069) controls.
BIDI_CONTROLS = frozenset(chr(c) for c in (*range(0x202A, 0x202F), *range(0x2066, 0x206A)))


def has_forbidden_characters(value: str, *, multiline: bool = False, bidi: bool = False) -> bool:
    """True when `value` holds a control character or lone surrogate (`multiline` allows line
    breaks and tabs) or, with `bidi`, a bidi override or isolate control."""
    allowed = _LINE_BREAKS_AND_TABS if multiline else frozenset()
    return any(
        (unicodedata.category(c) in _FORBIDDEN_CATEGORIES and c not in allowed)
        or (bidi and c in BIDI_CONTROLS)
        for c in value
    )


def _validator(multiline: bool, bidi: bool, code: str, message: str) -> Callable[[str], str]:
    def check(value: str) -> str:
        if has_forbidden_characters(value, multiline=multiline, bidi=bidi):
            raise PydanticCustomError(code, message)
        return value

    return check


def single_line(
    *, bidi: bool = False, code: str = TEXT_INVALID, message: str = TEXT_INVALID_MESSAGE
) -> Callable[[str], str]:
    """Validator (for `AfterValidator`): no control characters at all."""
    return _validator(False, bidi, code, message)


def multi_line(
    *, bidi: bool = False, code: str = TEXT_INVALID, message: str = TEXT_INVALID_MESSAGE
) -> Callable[[str], str]:
    """Validator (for `AfterValidator`): newline, carriage return and tab are allowed."""
    return _validator(True, bidi, code, message)
