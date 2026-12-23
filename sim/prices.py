"""Turns a wanted amount into a price someone would charge, in whole paise."""

import numpy as np

from sim.config import Amounts, SimConfig
from sim.shops import Floats, Ints

# Positions in a category's `rounding` weights.
ENDS_IN_9, ROUND, EXACT = 0, 1, 2


def _ending(rupees: Floats, end: int, step: int) -> Floats:
    """Return the nearest amount of rupees that is `end` above a multiple of `step`."""
    result: Floats = np.maximum(np.rint((rupees - end) / step), 0) * step + end
    return result


def to_price(wanted: Floats, style: Ints, amounts: Amounts, limit: int) -> Ints:
    """Round each wanted amount of paise in its style. No price is above the card's limit."""
    rupees = wanted / 100
    tag = np.where(rupees < 1_000, _ending(rupees, 9, 10), _ending(rupees, 99, 100)) * 100

    tops, steps = np.array(amounts.round_steps).T
    step = steps[np.minimum(np.searchsorted(tops, wanted, side="right"), len(steps) - 1)]
    even = np.maximum(np.rint(wanted / step), 1) * step

    price = np.select([style == ENDS_IN_9, style == ROUND], [tag, even], default=np.rint(wanted))
    kept = np.clip(price, amounts.min_paise, min(limit, amounts.max_paise))
    paise: Ints = kept.astype(np.int64)
    return paise


class Pricer:
    """Prices for every payment, genuine or not, so that rounding cannot give fraud away."""

    def __init__(self, config: SimConfig) -> None:
        self._amounts = config.amounts
        rounding = np.array([kind.rounding for kind in config.categories.values()])
        self._rounding = np.cumsum(rounding, axis=1) / rounding.sum(axis=1, keepdims=True)

    def prices(
        self, wanted: Floats, category: Ints, limit: int, over: Floats, rounding: Floats
    ) -> Ints:
        """Return prices in each category's style. `over` and `rounding` are uniform draws."""
        low, high = self._amounts.over_limit
        # Not the limit itself: a pile of payments at exactly the limit would look odd.
        wanted = np.where(wanted > limit, limit * (low + (high - low) * over), wanted)
        style = (rounding[:, np.newaxis] >= self._rounding[category]).sum(axis=1)
        return to_price(wanted, np.minimum(style, 2), self._amounts, limit)
