"""Devices and network addresses. Each has a number inside the simulator and a token outside."""

from dataclasses import dataclass

import numpy as np

from sim.config import SimConfig
from sim.people import Card
from sim.shops import Bools, Floats, Ints, choose


@dataclass(frozen=True)
class Devices:
    """Numbers of devices: every card's own ones first, then one for each household."""

    cards: int
    households: int

    @property
    def count(self) -> int:
        return 3 * self.cards + self.households

    def phone(self, card: Card) -> int:
        return card.number

    def second(self, card: Card) -> int:
        """A laptop or a tablet."""
        return self.cards + card.number

    def new_phone(self, card: Card) -> int:
        """The phone that replaces the first one."""
        return 2 * self.cards + card.number

    def family(self, household: int) -> int:
        return 3 * self.cards + household


class Addresses:
    """Numbers of network addresses: homes, places on trips, mobile networks, hostels, households.

    A mobile address belongs to one city and serves everyone there.
    """

    def __init__(self, config: SimConfig, hostels: int, households: int) -> None:
        self._cards = config.world.cards
        self._mobile = 2 * self._cards
        self._hostels = self._mobile + config.network.mobile_addresses
        self._households = self._hostels + hostels
        self.count = self._households + households
        # Every city gets one address, and the rest follow the number of customers.
        cities = len(config.cities.tiers)
        spare = config.network.mobile_addresses - cities
        evenly = (np.arange(spare) + 0.5) / max(spare, 1)
        more = choose(np.array(config.cities.weights), evenly)
        self._in_city = 1 + np.bincount(more, minlength=cities)
        self._first = np.cumsum(self._in_city) - self._in_city

    def home(self, card: Card) -> int:
        if card.hostel is not None:
            return self._hostels + card.hostel
        if card.household is not None:
            return self._households + card.household
        return card.number

    def on_trip(self, card: Card) -> int:
        return self._cards + card.number

    def mobile(self, city: Ints, uniform: Floats) -> Ints:
        """Return one of the city's mobile addresses for each payment."""
        position = (uniform * self._in_city[city]).astype(np.int64)
        found: Ints = self._mobile + self._first[city] + position
        return found

    def is_mobile(self, address: Ints) -> Bools:
        return (address >= self._mobile) & (address < self._hostels)
