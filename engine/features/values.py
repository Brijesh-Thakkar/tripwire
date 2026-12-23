"""What a feature value can be, and how it is written for people and for a model (FEAT-6)."""

from enum import IntEnum
from typing import Literal

SECOND = 1_000
MINUTE = 60 * SECOND
HOUR = 60 * MINUTE
DAY = 24 * HOUR


class Missing(IntEnum):
    """Why there is no value. Every real value is 0 or more, so neither can be taken for one.

    The numbers are the encoding for the model and for saved rows: a tree can split off each case.
    """

    NO_HISTORY = -1  # nothing to compare with: too new, or dropped as a hub (ML-4)
    NO_ANSWER = -2  # the store did not answer, or its table is too old


# Counts, paise, milliseconds and positions in a list are whole. Ratios and shares are floats.
Value = int | float | Missing
Kind = Literal["count", "paise", "ratio", "share", "duration", "days", "flag", "hour", "choice"]
FLOATS = ("ratio", "share")


def decode(number: float) -> Value:
    """Turn a saved number back into the value it stands for."""
    return Missing(int(number)) if number < 0 else number


def plural(count: int, unit: str) -> str:
    return f"{count:,} {unit}" if count == 1 else f"{count:,} {unit}s"


def rupees(paise: int) -> str:
    """Write paise as rupees with Indian digit groups, such as ₹10,00,000.00."""
    whole, rest = divmod(paise, 100)
    head, tail = str(whole)[:-3], str(whole)[-3:]
    groups = [head[max(end - 2, 0) : end] for end in range(len(head), 0, -2)][::-1]
    return f"₹{','.join([*groups, tail])}.{rest:02d}"


def duration(milliseconds: int) -> str:
    for size, unit in ((DAY, "day"), (HOUR, "hour"), (MINUTE, "minute")):
        if milliseconds >= size:
            return plural(milliseconds // size, unit)
    return plural(milliseconds // SECOND, "second")


def write(value: float, kind: Kind, unit: str = "", choices: tuple[str, ...] = ()) -> str:
    """Write a real value in plain words."""
    match kind:
        case "ratio":
            return f"{value:,.2f} times"
        case "share":
            return f"{value:.1%}"
    whole = int(value)
    match kind:
        case "count":
            return plural(whole, unit)
        case "paise":
            return rupees(whole)
        case "duration":
            return duration(whole)
        case "days":
            return plural(whole, "day")
        case "flag":
            return "yes" if whole else "no"
        case "hour":
            return f"between {whole:02d}:00 and {(whole + 1) % 24:02d}:00"
        case "choice":
            return choices[whole]
