"""What genuine customers intend to pay. A later decision may still change what happens."""

from dataclasses import dataclass, fields
from typing import Any, Self

import numpy as np
from numpy.typing import ArrayLike

from sim.clock import DAY, HOUR
from sim.people import Card
from sim.prices import to_price
from sim.shops import ONLINE, Bools, Floats, Ints, choose
from sim.world import World

IN_SHOP, WEB, APP = 0, 1, 2  # positions in CHANNELS
CHANNELS = ("shop", "web", "app")

SHOPPING = 0  # why a payment exists. Part of its number, so one source never moves another.


@dataclass(frozen=True)
class Payments:
    """One entry for each payment. Everything is a number that only the simulator understands."""

    # These four name the payment. They never change when another payment is added.
    card: Ints
    source: Ints
    session: Ints
    position: Ints

    time_ms: Ints
    amount_paise: Ints
    category: Ints
    merchant: Ints
    device: Ints
    address: Ints
    channel: Ints

    # Facts that the bank is never told.
    second_device: Bools
    family_device: Bools
    new_phone: Bools
    hostel_address: Bools

    def __len__(self) -> int:
        return len(self.card)

    @classmethod
    def of(cls, count: int, **values: ArrayLike) -> Self:
        """Build `count` payments. A single value is repeated. A field left out is zero or false."""
        columns: dict[str, Any] = {}
        for field in fields(cls):
            kind = np.bool_ if field.type is Bools else np.int64
            columns[field.name] = np.broadcast_to(
                np.asarray(values.pop(field.name, 0), dtype=kind), count
            )
        assert not values, f"unknown fields: {sorted(values)}"  # noqa: S101
        return cls(**columns)

    @classmethod
    def join(cls, parts: list[Self]) -> Self:
        names = [field.name for field in fields(cls)]
        return cls(**{name: np.concatenate([getattr(p, name) for p in parts]) for name in names})

    def where(self, keep: Bools) -> Self:
        return type(self)(**{f.name: getattr(self, f.name)[keep] for f in fields(self)})


class Planner:
    """Plans one card at a time, from that card's own streams and settings that nobody changes."""

    def __init__(self, world: World) -> None:
        config = world.config
        kinds = list(config.categories.values())
        self._world = world
        self._config = config
        self._end = config.world.days * DAY
        self._category_weights = np.array([kind.weight for kind in kinds])
        self._median = np.array([kind.median_paise for kind in kinds], dtype=np.float64)
        self._sigma = np.array([kind.sigma for kind in kinds])
        self._online_share = np.array([kind.online_share for kind in kinds])
        rounding = np.array([kind.rounding for kind in kinds])
        self._rounding = np.cumsum(rounding, axis=1) / rounding.sum(axis=1, keepdims=True)
        self._hours = np.array(config.activity.hour_weights)

        weekdays = np.array(config.activity.weekday_weights)
        days = np.arange(config.world.days)
        self._busyness = (weekdays / weekdays.mean())[(days + config.world.start_weekday) % 7]
        for festival in config.festivals:
            self._busyness[festival.start_day : festival.end_day] *= festival.factor

    def plan(self, card: Card) -> Payments:
        """Return this card's payments, in no particular order."""
        planned = self._shopping(card)
        return planned.where((planned.time_ms >= card.opened_ms) & (planned.time_ms < self._end))

    def _stream(self, card: Card, purpose: str) -> np.random.Generator:
        return self._world.streams.get("card", card.number, purpose)

    def _session_times(self, card: Card) -> Ints:
        counts = self._stream(card, "sessions").poisson(card.sessions_per_day * self._busyness)
        day = np.repeat(np.arange(len(counts)), counts)
        uniform = self._stream(card, "hours").random((len(day), 2))
        hour = choose(self._hours, uniform[:, 0])
        moment = hour * HOUR + (uniform[:, 1] * HOUR).astype(np.int64) + card.hour_shift_ms
        times: Ints = day * DAY + moment % DAY
        return times

    def _shopping(self, card: Card) -> Payments:
        times = self._session_times(card)
        count = len(times)
        category = choose(self._category_weights, self._stream(card, "category").random(count))
        online = self._stream(card, "online").random(count) < self._online_share[category]
        merchant = self._merchants(card, category, online)
        address = self._addresses(card, online)
        devices = self._world.devices
        share = self._config.second_device.use if card.has_second_device else 0.0
        second = self._uses(card, "second_device", share, online)
        replaced = times >= (self._end if card.new_phone_ms is None else card.new_phone_ms)
        phone = np.where(replaced, devices.new_phone(card), devices.phone(card))
        device = np.where(second, devices.second(card), phone)
        family = np.zeros(count, dtype=np.bool_)
        if card.household is not None:
            family = self._uses(card, "family_device", self._config.households.use, online)
            device = np.where(family, devices.family(card.household), device)
        return Payments.of(
            count,
            card=card.number,
            source=SHOPPING,
            session=np.arange(count),
            time_ms=times,
            amount_paise=self._amounts(card, category, merchant),
            category=category,
            merchant=merchant,
            device=device,
            address=address,
            channel=self._channels(card, online),
            second_device=second & ~family,
            family_device=family,
            new_phone=replaced & ~second & ~family,
            hostel_address=(card.hostel is not None)
            & (address == self._world.addresses.home(card)),
        )

    def _uses(self, card: Card, device: str, share: float, online: Bools) -> Bools:
        """Return the payments made on this device. In shops people always use their phone."""
        chosen: Bools = online & (self._stream(card, f"{device}_use").random(len(online)) < share)
        return chosen

    def _merchants(self, card: Card, category: Ints, online: Bools) -> Ints:
        """Most payments go to the customer's favourites, the rest to any popular shop."""
        shops = self._config.shops
        shape = (len(self._median), 2, shops.favourites)
        favourites = self._stream(card, "favourites").random(shape)
        uniform = self._stream(card, "merchant").random((len(category), 3))
        slot = (uniform[:, 1] * shops.favourites).astype(np.int64)
        favourite = favourites[category, online.astype(np.int64), slot]
        # A favourite is a fixed draw, so it always leads to the same shop.
        draw = np.where(uniform[:, 0] < shops.favourite_share, favourite, uniform[:, 2])
        place = np.where(online, ONLINE, card.city + 1)
        return self._world.finder.find(category, place, draw)

    def _amounts(self, card: Card, category: Ints, merchant: Ints) -> Ints:
        amounts = self._config.amounts
        count = len(category)
        spread = np.exp(self._sigma[category] * self._stream(card, "amount").normal(size=count))
        level = card.amount_factor * self._world.merchants.price_factor[merchant]
        wanted: Floats = self._median[category] * spread * level
        uniform = self._stream(card, "rounding").random((count, 2))
        low, high = amounts.over_limit
        # Not the limit itself: a pile of payments at exactly the limit would look odd.
        allowed = card.limit_paise * (low + (high - low) * uniform[:, 0])
        wanted = np.where(wanted > card.limit_paise, allowed, wanted)
        style = (uniform[:, 1:] >= self._rounding[category]).sum(axis=1)
        return to_price(wanted, np.minimum(style, 2), amounts, card.limit_paise)

    def _addresses(self, card: Card, online: Bools) -> Ints:
        """Online payments mostly come from home. Payments in shops use the phone's network."""
        uniform = self._stream(card, "address").random((len(online), 2))
        at_home = online & (uniform[:, 0] < self._config.network.home_share)
        city = np.full(len(online), card.city)
        mobile = self._world.addresses.mobile(city, uniform[:, 1])
        return np.where(at_home, self._world.addresses.home(card), mobile)

    def _channels(self, card: Card, online: Bools) -> Ints:
        app = self._stream(card, "channel").random(len(online)) < self._config.shops.app_share
        return np.where(online, np.where(app, APP, WEB), IN_SHOP)


def plan_payments(world: World) -> Payments:
    """Plan every card. The order is by card, not by time."""
    planner = Planner(world)
    return Payments.join([planner.plan(card) for card in world.cards])
