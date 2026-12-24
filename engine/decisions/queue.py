"""The price of one review slot (lambda, DEC-2).

The team has a number of slots each day. A steady day uses them at the pace at which payments
arrive. The price goes up while more slots are taken than that, and down while fewer are.

    price = (base + unit) * exp(strength * ahead) - unit, and never below 0

`ahead` is the share of the day's slots that are taken, minus the share of the day's payments that
have come. `base` is the price on a steady day, set from data before the scoring period. The unit
lets a price that starts at 0 move too.
"""

import math
from bisect import bisect_right
from typing import Annotated

from pydantic import Field

from engine.features.values import HOUR
from engine.strict import Strict

Share = Annotated[float, Field(ge=0, le=1)]


class SlotPrice(Strict):
    base_paise: Annotated[int, Field(ge=0)]
    unit_paise: Annotated[int, Field(gt=0)]
    strength: Annotated[float, Field(ge=0)]
    slots: Annotated[int, Field(ge=0)]
    # The share of a usual day's payments that have come by the end of each hour.
    by_hour: Annotated[tuple[Share, ...], Field(min_length=24, max_length=24, strict=False)]

    def come(self, day_ms: int) -> float:
        """Return the share of the day's payments that usually have come by this moment."""
        hour, rest = divmod(day_ms, HOUR)
        before = self.by_hour[hour - 1] if hour else 0.0
        return before + (self.by_hour[hour] - before) * rest / HOUR

    def price(self, taken: int, day_ms: int) -> int | None:
        """Return the price in whole paise, or None if no slot is left today."""
        if taken >= self.slots:
            return None
        ahead = taken / self.slots - self.come(day_ms)
        price = (self.base_paise + self.unit_paise) * math.exp(self.strength * ahead)
        return max(round(price - self.unit_paise), 0)


class Queue:
    """Counts the slots that were taken today, by the time of the payments."""

    def __init__(self, day_start_ms: int) -> None:
        self._start, self._day_ms = day_start_ms, 24 * HOUR
        self._day = -1
        self.taken = 0

    def now(self, at_ms: int) -> int:
        """Move to this moment and return the milliseconds since midnight."""
        day, rest = divmod(at_ms - self._start, self._day_ms)
        if day != self._day:
            self._day, self.taken = day, 0
        return rest

    def take(self) -> None:
        self.taken += 1


def hour_shares(day_ms: list[int]) -> tuple[float, ...]:
    """Return the share of these payments that had come by the end of each hour of the day."""
    ordered = sorted(day_ms)
    if not ordered:
        return tuple((hour + 1) / 24 for hour in range(24))
    return tuple(bisect_right(ordered, (h + 1) * HOUR - 1) / len(ordered) for h in range(24))
