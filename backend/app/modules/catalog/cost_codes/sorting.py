"""Natural-sort key for cost codes (S2-002). Stored in `cost_codes.sort_key`.

Lower-cases the code and left-pads every run of ASCII digits to `DIGIT_WIDTH` characters, so
`03-100` sorts before `03-1000` and `2` before `10` with a plain string ORDER BY (no ICU
collation). The width is the longest code (20 characters), so any digit run compares as a number.
"""

import re

DIGIT_WIDTH = 20
_DIGITS = re.compile(r"[0-9]+")


def natural_sort_key(code: str) -> str:
    return _DIGITS.sub(lambda m: m.group().zfill(DIGIT_WIDTH), code.lower())
