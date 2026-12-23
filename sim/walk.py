"""Walks through planned payments one simulated minute at a time (SIM-2).

These are intentions. A later decision may change what really happens, and a reaction may add a
payment to any later minute, so quiet minutes are visited too.
"""

from collections.abc import Iterator

import numpy as np
import polars as pl

from sim.clock import DAY, MINUTE


def minutes(public: pl.DataFrame, days: int) -> Iterator[tuple[int, pl.DataFrame]]:
    """Yield every minute of the world with its payments, earliest first.

    It takes the public table only, so no hidden fact can travel with a payment.
    """
    times = public["time_ms"].to_numpy()
    if len(times) and (np.any(times[1:] < times[:-1]) or times[0] < 0 or times[-1] >= days * DAY):
        raise ValueError("payments must be sorted by time and lie inside the world")
    count = days * DAY // MINUTE
    ends = np.searchsorted(times, np.arange(1, count + 1) * MINUTE, side="left").tolist()
    start = 0
    for minute, end in enumerate(ends):
        yield minute, public.slice(start, end - start)
        start = end
