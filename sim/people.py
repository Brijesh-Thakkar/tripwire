"""Cards and the people behind them: who lives together, and what each customer is like."""

import math
from dataclasses import dataclass

import numpy as np

from sim.clock import DAY, HOUR
from sim.config import SimConfig
from sim.shops import choose
from sim.streams import Streams


@dataclass(frozen=True)
class Group:
    """A hostel or a household: cards that live at one address."""

    city: int
    cards: tuple[int, ...]


@dataclass(frozen=True)
class Trip:
    city: int
    first_day: int
    end_day: int  # the first day back home


@dataclass(frozen=True)
class Card:
    """One card and its only user. All of it is hidden from the bank, unless a payment shows it."""

    number: int
    hostel: int | None
    household: int | None
    city: int
    age_band: int
    email_domain: int
    opened_ms: int  # negative if the card is older than the world
    amount_factor: float  # this customer's spending, against the average customer's
    usual_paise: int  # a typical amount for this card
    limit_paise: int
    sessions_per_day: float
    hour_shift_ms: int
    has_second_device: bool
    new_phone_ms: int | None  # when a new phone replaces the first one
    trip: Trip | None
    large_purchase_ms: int | None  # when the customer buys one unusually large thing
    subscriptions: int

    @property
    def is_new(self) -> bool:
        return self.opened_ms >= 0


def build_groups(config: SimConfig, streams: Streams) -> tuple[list[Group], list[Group]]:
    """Return the hostels and the households. Nobody is in two groups."""
    order = streams.get("world", 0, "groups").permutation(config.world.cards)
    cities = np.array(config.cities.weights)
    placed = 0

    def group(rng: np.random.Generator, size: tuple[int, int]) -> Group:
        nonlocal placed
        city = choose(cities, rng.random(1))
        end = placed + int(rng.integers(size[0], size[1] + 1))
        members = tuple(sorted(order[placed:end].tolist()))
        placed = end
        return Group(city=int(city[0]), cards=members)

    hostels = [
        group(streams.get("hostel", number, "members"), config.hostels.size)
        for number in range(config.hostels.count)
    ]
    households: list[Group] = []
    enough = placed + config.households.share * config.world.cards
    while placed < enough:
        rng = streams.get("household", len(households), "members")
        households.append(group(rng, config.households.size))
    return hostels, households


def typical_paise(config: SimConfig) -> float:
    """The geometric mean of the category medians, which is the average customer's usual amount."""
    kinds = config.categories.values()
    logs = sum(kind.weight * math.log(kind.median_paise) for kind in kinds)
    return math.exp(logs / sum(kind.weight for kind in kinds))


def mean_sessions_per_day(config: SimConfig) -> float:
    """The mean card's sessions on a plain day, so that the world reaches payments_per_day.

    It comes from the settings only. Scaling to the payments that were drawn would tie every card
    to every other card.
    """
    world = config.world
    extra_festival_days = sum(f.days * (f.factor - 1) for f in config.festivals)
    busyness = 1 + extra_festival_days / world.days
    # New cards arrive evenly, so on average they are there for half of the world.
    present = 1 - config.new_cards.share / 2
    payments_per_session = 1 + config.bursts.share * (sum(config.bursts.size) / 2 - 1)
    shopping = world.payments_per_day - config.subscriptions_per_day
    return shopping / (world.cards * present * busyness * payments_per_session)


def is_chosen(streams: Streams, number: int, trait: str, share: float) -> bool:
    """Decide a trait from a stream of its own, so changing one trait moves no other."""
    return bool(streams.get("card", number, trait).random() < share)


def one_moment(
    config: SimConfig, streams: Streams, number: int, opened_ms: int, trait: str, share: float
) -> int | None:
    """Return a moment between the card's first and last day in the world, or None."""
    if not is_chosen(streams, number, trait, share):
        return None
    start = max(opened_ms, 0)
    moment = streams.get("card", number, f"{trait}_time").random()
    return start + int(moment * (config.world.days * DAY - start))


def plan_trip(
    config: SimConfig, streams: Streams, number: int, opened_ms: int, home: int
) -> Trip | None:
    """Return whole days in another city, from the day the card starts at the earliest, or None."""
    if not is_chosen(streams, number, "travel", config.travel.share):
        return None
    rng = streams.get("card", number, "trip")
    length = int(rng.integers(config.travel.days[0], config.travel.days[1] + 1))
    uniform = rng.random(2)
    earliest = max(opened_ms, 0) // DAY
    room = max(config.world.days - length - earliest, 0)
    first_day = earliest + int(uniform[0] * (room + 1))
    elsewhere = np.array(config.cities.weights)
    elsewhere[home] = 0
    return Trip(
        city=int(choose(elsewhere, uniform[1:])[0]),
        first_day=first_day,
        end_day=min(first_day + length, config.world.days),
    )


def count_subscriptions(config: SimConfig, streams: Streams, number: int) -> int:
    plans = config.subscriptions
    if not is_chosen(streams, number, "subscribes", plans.share):
        return 0
    rng = streams.get("card", number, "subscription count")
    return int(rng.integers(plans.count[0], plans.count[1] + 1))


def build_card(
    config: SimConfig,
    streams: Streams,
    number: int,
    home: tuple[int | None, int | None, int | None],
) -> Card:
    """Build one card from its own streams. `home` is its hostel, household and their city."""
    hostel, household, home_city = home
    people, amounts, activity = config.customers, config.amounts, config.activity

    uniform = streams.get("card", number, "customer").random(3)
    own_city = int(choose(np.array(config.cities.weights), uniform[:1])[0])
    city = own_city if home_city is None else home_city
    age_band = int(choose(np.array(people.age_weights), uniform[1:2])[0])
    popularity = np.array([k**-people.email_popularity for k in range(1, people.email_domains + 1)])
    email_domain = int(choose(popularity, uniform[2:])[0])

    rng = streams.get("card", number, "opening")
    is_new, moment, age = rng.random(), rng.random(), rng.exponential()
    if is_new < config.new_cards.share:
        opened_ms = int(moment * config.world.days * DAY)
    else:
        days = min(1 + age * people.existing_card_mean_days, people.existing_card_max_days)
        opened_ms = -int(days * DAY)

    normal = streams.get("card", number, "spending").normal(size=2)
    amount_factor = (
        math.exp(amounts.customer_sigma * normal[0])
        * config.cities.tier_amount_factors[config.cities.tiers[city]]
        * people.age_amount_factors[age_band]
    )
    usual = typical_paise(config) * amount_factor
    limit = usual * amounts.limit_times_usual * math.exp(amounts.limit_sigma * normal[1])
    limit = max(limit, usual * amounts.limit_min_times_usual)
    steps = math.ceil(limit / amounts.limit_step_paise)

    normal = streams.get("card", number, "activity").normal(size=2)
    # The mean of exp(sigma * normal) is exp(sigma^2 / 2).
    unevenness = math.exp(activity.sigma * normal[0] - activity.sigma**2 / 2)
    return Card(
        number=number,
        hostel=hostel,
        household=household,
        city=city,
        age_band=age_band,
        email_domain=email_domain,
        opened_ms=opened_ms,
        amount_factor=amount_factor,
        usual_paise=round(usual),
        limit_paise=min(steps * amounts.limit_step_paise, amounts.max_paise),
        sessions_per_day=min(mean_sessions_per_day(config) * unevenness, activity.max_per_day),
        hour_shift_ms=round(activity.hour_shift_hours * HOUR * normal[1]),
        has_second_device=is_chosen(streams, number, "second_device", config.second_device.share),
        new_phone_ms=one_moment(
            config, streams, number, opened_ms, "new_phone", config.new_phone.share
        ),
        trip=plan_trip(config, streams, number, opened_ms, city),
        large_purchase_ms=one_moment(
            config, streams, number, opened_ms, "first_large", config.first_large.share
        ),
        subscriptions=count_subscriptions(config, streams, number),
    )


def build_cards(
    config: SimConfig, streams: Streams, hostels: list[Group], households: list[Group]
) -> tuple[Card, ...]:
    homes: dict[int, tuple[int | None, int | None, int | None]] = {}
    for number, group in enumerate(hostels):
        homes |= dict.fromkeys(group.cards, (number, None, group.city))
    for number, group in enumerate(households):
        homes |= dict.fromkeys(group.cards, (None, number, group.city))
    nowhere = (None, None, None)
    return tuple(
        build_card(config, streams, number, homes.get(number, nowhere))
        for number in range(config.world.cards)
    )
