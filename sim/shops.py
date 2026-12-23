"""Merchants: what they sell, where they are, and how a customer finds one."""

from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray

from sim.config import SimConfig
from sim.streams import Streams

Ints = NDArray[np.int64]
Floats = NDArray[np.float64]
Bools = NDArray[np.bool_]

ONLINE = 0  # the place of an online shop. City number c is place c + 1.


def choose(weights: Floats, uniform: Floats) -> Ints:
    """Turn uniform numbers into positions, each as likely as its weight."""
    edges = np.cumsum(weights) / np.sum(weights)
    # The last edge can round to just under 1, so the result is kept inside the list.
    last = int(np.flatnonzero(weights)[-1])
    return np.minimum(np.searchsorted(edges, uniform, side="right"), last).astype(np.int64)


@dataclass(frozen=True)
class Merchants:
    """One entry for each merchant number."""

    category: Ints  # position in config.categories
    place: Ints
    popularity: Floats
    price_factor: Floats


def build_merchants(config: SimConfig, streams: Streams) -> Merchants:
    kinds = list(config.categories.values())
    shop_weights = np.array([kind.shop_weight for kind in kinds])
    city_weights = np.array(config.cities.weights)
    count = config.world.merchants
    uniform = np.empty((count, 3))
    normal = np.empty((count, 2))
    for number in range(count):
        uniform[number] = streams.get("merchant", number, "kind").random(3)
        normal[number] = streams.get("merchant", number, "size").normal(size=2)
    category = choose(shop_weights, uniform[:, 0])
    online = uniform[:, 1] < np.array([kind.online_share for kind in kinds])[category]
    # The first merchants give every category one online shop and one other shop.
    first = 2 * len(kinds)
    category[:first] = np.arange(first) // 2
    online[:first] = np.arange(first) % 2 == 0
    place = np.where(online, ONLINE, 1 + choose(city_weights, uniform[:, 2]))
    return Merchants(
        category=category,
        place=place,
        popularity=np.exp(config.shops.popularity_sigma * normal[:, 0]),
        price_factor=np.exp(config.amounts.merchant_sigma * normal[:, 1]),
    )


class ShopFinder:
    """Picks merchants by popularity among those of one category in one place."""

    def __init__(self, merchants: Merchants, categories: int, cities: int) -> None:
        self._places = cities + 1
        numbers: list[Ints] = []
        edges: list[Floats] = []
        for category in range(categories):
            same = merchants.category == category
            for place in range(self._places):
                found = np.flatnonzero(same & (merchants.place == place))
                if not len(found):  # a small city without such a shop: people go to another city
                    found = np.flatnonzero(same & (merchants.place != ONLINE))
                total = np.cumsum(merchants.popularity[found])
                numbers.append(found.astype(np.int64))
                # Cell k covers the numbers from k to k + 1, so one search serves every cell.
                edges.append(len(edges) + total / total[-1])
        self._numbers = np.concatenate(numbers)
        self._edges = np.concatenate(edges)
        self._last = np.cumsum([len(cell) for cell in numbers]) - 1

    def find(self, category: Ints, place: Ints, uniform: Floats) -> Ints:
        """Return one merchant number for each payment."""
        cell = category * self._places + place
        position = np.searchsorted(self._edges, cell + uniform, side="right")
        # Adding the cell can round up into the next one.
        found: Ints = self._numbers[np.minimum(position, self._last[cell])]
        return found
