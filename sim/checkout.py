"""Builds one fraud payment at a time, with the prices, shops, addresses and IDs of genuine ones.

Genuine payments are planned in bulk (sim/payments.py). Fraud depends on what happened before, so
it is made one by one. Both use the same Pricer, ShopFinder, Addresses and Ids.
"""

import math

import numpy as np

from sim.clock import DAY, HOUR
from sim.payments import APP, CHANNELS, WEB, favourite_draws
from sim.people import Card
from sim.prices import Pricer
from sim.records import PublicPayment
from sim.shops import ONLINE, choose
from sim.world import World


class Checkout:
    def __init__(self, world: World) -> None:
        config = world.config
        kinds = list(config.categories.values())
        self.world = world
        self.categories = list(config.categories)
        self.medians = np.array([kind.median_paise for kind in kinds], dtype=np.float64)
        self.sigmas = np.array([kind.sigma for kind in kinds])
        self.online_weights = np.array([kind.weight * kind.online_share for kind in kinds])
        if self.online_weights.sum() <= 0:
            raise ValueError("fraud happens online, so a category needs online payments")
        # How far a genuine amount in each category strays from the median: item, customer, shop.
        others = config.amounts.customer_sigma**2 + config.amounts.merchant_sigma**2
        self._spread = np.sqrt(self.sigmas**2 + others)
        self._pricer = Pricer(config)
        self._hours = np.array(config.activity.hour_weights)
        self._cities = np.array(config.cities.weights)

    def usual_category(self, wanted: float, rng: np.random.Generator) -> int:
        """Return where people spend this much online, so that size and rounding fit together."""
        distance = (math.log(wanted) - np.log(self.medians)) / self._spread
        fit = np.exp(-(distance**2 - np.min(distance**2)) / 2) / self._spread
        return int(choose(self.online_weights * fit, rng.random(1))[0])

    def online_category(self, rng: np.random.Generator) -> int:
        return int(choose(self.online_weights, rng.random(1))[0])

    def online_shop(self, category: int, rng: np.random.Generator) -> int:
        return self._shop(category, float(rng.random()))

    def favourite_shop(self, card: Card, category: int, rng: np.random.Generator) -> int:
        """Return one of the shops that this customer returns to."""
        draws = favourite_draws(self.world, card)[category, 1]
        return self._shop(category, float(draws[rng.integers(len(draws))]))

    def _shop(self, category: int, draw: float) -> int:
        place = np.array([ONLINE])
        return int(self.world.finder.find(np.array([category]), place, np.array([draw]))[0])

    def price(self, wanted: float, category: int, card: Card, rng: np.random.Generator) -> int:
        over, rounding = rng.random(1), rng.random(1)
        kinds = np.array([category])
        return int(
            self._pricer.prices(np.array([wanted]), kinds, card.limit_paise, over, rounding)[0]
        )

    def usual_time(self, card: Card, rng: np.random.Generator) -> int:
        """Return a time of day at which this customer usually shops."""
        hour = int(choose(self._hours, rng.random(1))[0])
        return (hour * HOUR + int(rng.random() * HOUR) + card.hour_shift_ms) % DAY

    def mobile_address(self, rng: np.random.Generator, city: int | None = None) -> str:
        """Return an address that many customers of one city share."""
        if city is None:
            city = int(choose(self._cities, rng.random(1))[0])
        number = self.world.addresses.mobile(np.array([city]), rng.random(1))[0]
        return self.world.ids.get("net", int(number))

    def channel(self, rng: np.random.Generator) -> str:
        return CHANNELS[APP if rng.random() < self.world.config.shops.app_share else WEB]

    def record(
        self,
        card: Card,
        payment_id: str,
        time_ms: int,
        *,
        amount: int,
        category: int,
        merchant: int,
        device: str,
        address: str,
        channel: str,
        differs: bool,
    ) -> PublicPayment:
        world, ids = self.world, self.world.ids
        return PublicPayment(
            payment_id=payment_id,
            time_ms=time_ms,
            amount_paise=amount,
            card_id=ids.get("crd", card.number),
            device_id=device,
            merchant_id=ids.get("mer", merchant),
            address_id=address,
            email_domain_id=ids.get("dom", card.email_domain),
            merchant_category=self.categories[category],
            city_tier=world.config.cities.tiers[card.city],
            card_age_days=(time_ms - card.opened_ms) // DAY,
            age_band=world.config.customers.age_bands[card.age_band],
            channel=channel,
            shipping_city_matches=not differs,
        )
