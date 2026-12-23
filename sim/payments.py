"""What genuine customers intend to pay. A later decision may still change what happens."""

from dataclasses import dataclass, fields, replace
from typing import Any, Self

import numpy as np
from numpy.typing import ArrayLike

from sim.clock import DAY, HOUR, MINUTE
from sim.people import Card
from sim.prices import to_price
from sim.shops import ONLINE, Bools, Floats, Ints, choose
from sim.world import World

IN_SHOP, WEB, APP = 0, 1, 2  # positions in CHANNELS
CHANNELS = ("shop", "web", "app")

# Why a payment exists. It is part of a payment's number and of the names of its streams, so
# payments from one source never move those from another.
SHOPPING, LARGE, SUBSCRIPTION = 0, 1, 2
SOURCES = ("shopping", "large")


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
    shipping_differs: Bools

    # Facts that the bank is never told.
    second_device: Bools
    family_device: Bools
    new_phone: Bools
    hostel_address: Bools
    travelling: Bools
    first_large: Bools
    subscription: Bools
    burst: Bools
    card_check: Bools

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

        # The settings are shares of all payments, but only online ones can ship.
        shipping = config.shipping
        self._differs = np.full(config.world.days, shipping.differs_share / config.shipped_share)
        for festival in config.festivals:
            in_festival = shipping.festival_differs_share / config.shipped_share
            self._differs[festival.start_day : festival.end_day] = in_festival

    def plan(self, card: Card) -> Payments:
        """Return this card's payments, in no particular order."""
        parts = [self._shopping(card)]
        if card.large_purchase_ms is not None:
            parts.append(self._large_purchase(card, card.large_purchase_ms))
        parts += self._subscriptions(card)
        planned = Payments.join(parts)
        return planned.where((planned.time_ms >= card.opened_ms) & (planned.time_ms < self._end))

    def _stream(self, card: Card, purpose: str) -> np.random.Generator:
        return self._world.streams.get("card", card.number, purpose)

    def _draws(self, card: Card, source: int, purpose: str, count: int) -> Floats:
        """Return one uniform number for each payment, from this source's own stream."""
        return self._stream(card, f"{SOURCES[source]} {purpose}").random(count)

    def _session_times(self, card: Card) -> Ints:
        rate = card.sessions_per_day * self._busyness
        if card.trip is not None:
            rate[card.trip.first_day : card.trip.end_day] *= self._config.travel.activity_factor
        counts = self._stream(card, "sessions").poisson(rate)
        day = np.repeat(np.arange(len(counts)), counts)
        uniform = self._stream(card, "hours").random((len(day), 2))
        hour = choose(self._hours, uniform[:, 0])
        moment = hour * HOUR + (uniform[:, 1] * HOUR).astype(np.int64) + card.hour_shift_ms
        times: Ints = day * DAY + moment % DAY
        return times

    def _shopping(self, card: Card) -> Payments:
        starts = self._session_times(card)
        bursts = self._config.bursts
        rng = self._stream(card, "bursts")
        burst = rng.random(len(starts)) < bursts.share
        size = np.where(burst, rng.integers(bursts.size[0], bursts.size[1] + 1, len(starts)), 1)
        session = np.repeat(np.arange(len(starts)), size)
        count = len(session)
        position = np.arange(count) - np.repeat(np.cumsum(size) - size, size)
        # The first payment opens the session. The others follow within the burst's minutes.
        wait = self._stream(card, "burst times").random(count) * bursts.minutes * MINUTE
        times = starts[session] + np.where(position == 0, 0, wait).astype(np.int64)
        category = choose(self._category_weights, self._stream(card, "category").random(count))
        payments = self._complete(card, SHOPPING, times, category, session)
        return replace(payments, position=position, burst=burst[session])

    def _large_purchase(self, card: Card, moment: int) -> Payments:
        """One purchase at 10 to 40 times the card's usual amount."""
        settings = self._config.first_large
        rng = self._stream(card, "large")
        low, high = np.log(settings.times_usual)
        usual = card.usual_paise * np.exp(rng.uniform(low, high, size=1))
        names = list(self._config.categories)
        kind = names.index(settings.categories[rng.integers(len(settings.categories))])
        first = np.zeros(1, dtype=np.int64)
        return self._complete(card, LARGE, first + moment, first + kind, first, usual)

    def _subscriptions(self, card: Card) -> list[Payments]:
        """Regular small payments: one shop, one price, one time of day, from the phone."""
        plans = self._config.subscriptions
        rng = self._stream(card, "subscriptions")
        if rng.random() >= plans.share:
            return []
        kind = list(self._config.categories).index(plans.category)
        found = []
        for number in range(rng.integers(plans.count[0], plans.count[1] + 1)):
            rng = self._stream(card, f"subscription {number}")
            every = plans.weekly_days if rng.random() < plans.weekly_share else plans.monthly_days
            first = max(card.opened_ms, 0) // DAY + int(rng.random() * every)
            days = np.arange(first, self._config.world.days, every)
            moment = int(rng.random() * DAY)
            shop = self._world.finder.find(np.array([kind]), np.array([ONLINE]), rng.random(1))
            price = plans.prices_paise[rng.integers(len(plans.prices_paise))]
            channel = APP if rng.random() < self._config.shops.app_share else WEB
            delay = rng.integers(0, plans.delay_minutes * MINUTE, len(days))
            times = days * DAY + moment + delay
            device, replaced = self._phone(card, times)
            payments = Payments.of(
                len(days),
                card=card.number,
                source=SUBSCRIPTION,
                session=number,
                position=np.arange(len(days)),
                time_ms=times,
                amount_paise=min(price, card.limit_paise),
                category=kind,
                merchant=shop[0],
                device=device,
                address=self._world.addresses.home(card),
                channel=channel,
                new_phone=replaced,
                hostel_address=card.hostel is not None,
                subscription=True,
            )
            found.append(payments)
        return found

    def _phone(self, card: Card, times: Ints) -> tuple[Ints, Bools]:
        """Return the phone in use at each time, and whether it is the new one."""
        replaced = times >= (self._end if card.new_phone_ms is None else card.new_phone_ms)
        devices = self._world.devices
        return np.where(replaced, devices.new_phone(card), devices.phone(card)), replaced

    def _complete(
        self,
        card: Card,
        source: int,
        times: Ints,
        category: Ints,
        session: Ints,
        wanted: Floats | None = None,
    ) -> Payments:
        """Add the shop, price, device and address to payments with a time and a category.

        Payments of one session come from one place, so they share those draws.
        """
        count = len(times)
        day = times // DAY
        away = np.zeros(count, dtype=np.bool_)
        city = np.full(count, card.city)
        if card.trip is not None:
            away = (day >= card.trip.first_day) & (day < card.trip.end_day)
            city[away] = card.trip.city
        checks = self._config.card_checks
        # A large purchase is never a mere check.
        check = np.zeros(count, dtype=np.bool_)
        if source == SHOPPING:
            check = self._draws(card, source, "card check", count) < checks.share
        online = self._draws(card, source, "online", count) < self._online_share[category]
        online |= check
        merchant = self._merchants(card, source, category, online, city, away | check)
        if wanted is None:
            wanted = self._wanted(card, source, category, merchant, away)
        address = self._addresses(card, source, online, city, away, session)

        devices = self._world.devices
        device, replaced = self._phone(card, times)
        # In shops people always use their phone.
        second = family = np.zeros(count, dtype=np.bool_)
        if card.has_second_device:
            use = self._config.second_device.use
            second = online & (self._draws(card, source, "second_device", count)[session] < use)
            device = np.where(second, devices.second(card), device)
        if card.household is not None:
            use = self._config.households.use
            family = online & (self._draws(card, source, "family_device", count)[session] < use)
            device = np.where(family, devices.family(card.household), device)

        # A burst can run past the last midnight. plan() drops those payments later.
        day = np.minimum(day, len(self._differs) - 1)
        elsewhere = self._draws(card, source, "shipping", count) < self._differs[day]
        amount = self._prices(card, source, category, wanted)
        pick = self._draws(card, source, "check price", count) * len(checks.prices_paise)
        amount = np.where(check, np.array(checks.prices_paise)[pick.astype(np.int64)], amount)
        at_home = address == self._world.addresses.home(card)
        return Payments.of(
            count,
            card=card.number,
            source=source,
            session=session,
            time_ms=times,
            amount_paise=np.minimum(amount, card.limit_paise),
            category=category,
            merchant=merchant,
            device=device,
            address=address,
            channel=self._channels(card, source, online),
            shipping_differs=online & elsewhere & ~check,
            second_device=second & ~family,
            family_device=family,
            new_phone=replaced & ~second & ~family,
            hostel_address=at_home & (card.hostel is not None),
            travelling=away,
            first_large=source == LARGE,
            card_check=check,
        )

    def _merchants(
        self,
        card: Card,
        source: int,
        category: Ints,
        online: Bools,
        city: Ints,
        anywhere: Bools,
    ) -> Ints:
        """Most payments go to the customer's favourites. The rest, or `anywhere`, to any shop."""
        shops = self._config.shops
        shape = (len(self._median), 2, shops.favourites)
        favourites = self._stream(card, "favourites").random(shape)
        count = len(category)
        slot = self._draws(card, source, "favourite", count) * shops.favourites
        favourite = favourites[category, online.astype(np.int64), slot.astype(np.int64)]
        # A favourite is a fixed draw, so it always leads to the same shop.
        known = ~anywhere & (self._draws(card, source, "known shop", count) < shops.favourite_share)
        draw = np.where(known, favourite, self._draws(card, source, "any shop", count))
        place = np.where(online, ONLINE, city + 1)
        return self._world.finder.find(category, place, draw)

    def _wanted(
        self, card: Card, source: int, category: Ints, merchant: Ints, away: Bools
    ) -> Floats:
        """Return amounts before rounding: by category, customer, shop and trip."""
        rng = self._stream(card, f"{SOURCES[source]} amount")
        spread = np.exp(self._sigma[category] * rng.normal(size=len(category)))
        level = card.amount_factor * self._world.merchants.price_factor[merchant]
        trip = np.where(away, self._config.travel.amount_factor, 1.0)
        wanted: Floats = self._median[category] * spread * level * trip
        return wanted

    def _prices(self, card: Card, source: int, category: Ints, wanted: Floats) -> Ints:
        amounts = self._config.amounts
        count = len(category)
        low, high = amounts.over_limit
        # Not the limit itself: a pile of payments at exactly the limit would look odd.
        share = low + (high - low) * self._draws(card, source, "over limit", count)
        wanted = np.where(wanted > card.limit_paise, card.limit_paise * share, wanted)
        uniform = self._draws(card, source, "rounding", count)[:, np.newaxis]
        style = (uniform >= self._rounding[category]).sum(axis=1)
        return to_price(wanted, np.minimum(style, 2), amounts, card.limit_paise)

    def _addresses(
        self,
        card: Card,
        source: int,
        online: Bools,
        city: Ints,
        away: Bools,
        session: Ints,
    ) -> Ints:
        """Online payments mostly come from where people sleep, others from the phone's network."""
        count = len(online)
        inside = self._draws(card, source, "indoors", count)[session]
        network = self._draws(card, source, "mobile", count)[session]
        addresses = self._world.addresses
        room = np.where(away, addresses.on_trip(card), addresses.home(card))
        indoors = online & (inside < self._config.network.home_share)
        return np.where(indoors, room, addresses.mobile(city, network))

    def _channels(self, card: Card, source: int, online: Bools) -> Ints:
        app = self._draws(card, source, "channel", len(online)) < self._config.shops.app_share
        return np.where(online, np.where(app, APP, WEB), IN_SHOP)


def plan_payments(world: World) -> Payments:
    """Plan every card. The order is by card, not by time."""
    planner = Planner(world)
    return Payments.join([planner.plan(card) for card in world.cards])
