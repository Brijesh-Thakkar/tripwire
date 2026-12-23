"""Repeated refusals raise the risk of a card, device or address (SEC-4).

An attacker who may try again and again finds what passes. So each refusal of the last day beyond
the first few adds to the odds of fraud. The first few are free, because a genuine customer who
was refused often tries again: with two refusals nothing changes.

An address that a crowd shares, such as a mobile network, says nothing about one person. So its
refusals do not count.
"""

import math
from collections.abc import Callable, Sequence
from typing import Annotated

from pydantic import Field

from engine.features.registry import Registry
from engine.scoring.calibration import SMALLEST
from engine.strict import Strict


class Caution(Strict):
    free: Annotated[int, Field(ge=2)]  # refusals that change nothing. SEC-4 asks for two
    step: Annotated[float, Field(ge=0)]  # added to the log-odds for each further one


def refusals(registry: Registry) -> Callable[[Sequence[float]], int]:
    """Return a function that reads the most refusals of the card, the device and the address."""
    names = registry.names
    card, device = names.index("card_declines_1d"), names.index("device_declines_1d")
    address, crowd = names.index("address_declines_1d"), names.index("address_is_hub")

    def count(values: Sequence[float]) -> int:
        private = values[address] if values[crowd] == 0 else 0
        # Without an answer from the store the value is below 0, and counts as none.
        return int(max(values[card], values[device], private, 0))

    return count


def raised(p: float, refused: int, caution: Caution) -> float:
    """Return p after the refusals. It never goes down."""
    extra = refused - caution.free
    if extra <= 0 or not caution.step:
        return p
    odds = math.log(p / (1 - p)) + caution.step * extra
    return max(p, min(1 / (1 + math.exp(-odds)), 1 - SMALLEST))
