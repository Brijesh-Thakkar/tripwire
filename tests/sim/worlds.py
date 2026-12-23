"""Small worlds for tests. Full worlds are too slow for `make check`."""

import math
from collections.abc import Mapping
from typing import Any

from sim.config import SimConfig, load_config


def close(count: int, total: int, share: float) -> bool:
    """Within four standard errors, which chance alone breaks about once in 16,000 times."""
    return abs(count / total - share) <= 4 * math.sqrt(share * (1 - share) / total)


def small(cards: int, days: int, changes: Mapping[str, Any] | None = None) -> SimConfig:
    """Return the default settings for fewer cards, with the same payments for each card."""
    scale = cards / 12_000
    base: dict[str, Any] = {
        "world": {"cards": cards, "days": days, "payments_per_day": 8_000 * scale},
        "festivals": [
            {"start_day": days // 4, "days": 2, "factor": 2.0},
            {"start_day": 3 * days // 4, "days": 2, "factor": 2.0},
        ],
        "hostels": {"count": 2, "size": [cards // 40, cards // 30]},
    }
    for table, values in (changes or {}).items():
        base[table] = base[table] | values if isinstance(base.get(table), dict) else values
    return load_config(base)
