"""Loads config/sim.toml and config/seeds.toml. Unknown keys and impossible values are errors."""

import json
import tomllib
from collections.abc import Mapping
from itertools import pairwise
from pathlib import Path
from typing import Annotated, Any, Self

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, model_validator

CONFIG_DIR = Path(__file__).resolve().parents[1] / "config"


def _ordered[T: (int, float)](pair: tuple[T, T]) -> tuple[T, T]:
    if pair[0] > pair[1]:
        raise ValueError("the lowest value must come first")
    return pair


def _some_weight(weights: tuple[float, ...]) -> tuple[float, ...]:
    if sum(weights) <= 0:
        raise ValueError("at least one weight must be above zero")
    return weights


def _at_least_two(size: tuple[int, int]) -> tuple[int, int]:
    if size[0] < 2:
        raise ValueError("the smallest size must be at least 2")
    return size


Count = Annotated[int, Field(ge=1)]
Share = Annotated[float, Field(ge=0, le=1)]
Positive = Annotated[float, Field(gt=0)]
Paise = Annotated[int, Field(ge=1)]
Weight = Annotated[float, Field(ge=0)]
Weights = Annotated[tuple[Weight, ...], AfterValidator(_some_weight)]
CountRange = Annotated[tuple[Count, Count], AfterValidator(_ordered)]
PaiseRange = Annotated[tuple[Paise, Paise], AfterValidator(_ordered)]
PositiveRange = Annotated[tuple[Positive, Positive], AfterValidator(_ordered)]
ShareRange = Annotated[tuple[Share, Share], AfterValidator(_ordered)]


class Settings(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", frozen=True, allow_inf_nan=False)


class WorldSize(Settings):
    days: Count
    cards: Count
    merchants: Count
    payments_per_day: Positive
    start_weekday: Annotated[int, Field(ge=0, le=6)]


class Cities(Settings):
    tiers: Annotated[tuple[Annotated[int, Field(ge=1, le=3)], ...], Field(min_length=2)]
    weights: Weights
    tier_amount_factors: dict[int, Positive]

    @model_validator(mode="after")
    def _match(self) -> Self:
        if len(self.weights) != len(self.tiers):
            raise ValueError("cities need one weight for each tier entry")
        if sum(weight > 0 for weight in self.weights) < 2:
            raise ValueError("people travel, so at least two cities need a weight above zero")
        if not set(self.tiers) <= set(self.tier_amount_factors):
            raise ValueError("each city tier needs an amount factor")
        return self


class Customers(Settings):
    age_bands: Annotated[tuple[str, ...], Field(min_length=1)]
    age_weights: Weights
    age_amount_factors: tuple[Positive, ...]
    email_domains: Count
    email_popularity: Weight
    existing_card_mean_days: Positive
    existing_card_max_days: Count

    @model_validator(mode="after")
    def _match(self) -> Self:
        if not len(self.age_bands) == len(self.age_weights) == len(self.age_amount_factors):
            raise ValueError("each age band needs one weight and one amount factor")
        if len(set(self.age_bands)) != len(self.age_bands):
            raise ValueError("age bands must differ")
        return self


class Activity(Settings):
    sigma: Weight
    max_per_day: Positive
    hour_shift_hours: Weight
    hour_weights: Annotated[Weights, Field(min_length=24, max_length=24)]
    weekday_weights: Annotated[Weights, Field(min_length=7, max_length=7)]


class Amounts(Settings):
    min_paise: Paise
    max_paise: Paise
    customer_sigma: Weight
    merchant_sigma: Weight
    limit_times_usual: Positive
    limit_sigma: Weight
    limit_min_times_usual: Positive
    over_limit: ShareRange
    limit_step_paise: Paise
    round_steps: Annotated[tuple[tuple[Paise, Paise], ...], Field(min_length=1)]

    @model_validator(mode="after")
    def _match(self) -> Self:
        if self.min_paise > self.max_paise:
            raise ValueError("min_paise must not be above max_paise")
        if self.max_paise % self.limit_step_paise:
            raise ValueError("max_paise must be a whole number of limit steps")
        if any(low[0] >= high[0] for low, high in pairwise(self.round_steps)):
            raise ValueError("round_steps must be in rising order")
        if self.round_steps[-1][0] <= self.max_paise:
            raise ValueError("the last of round_steps must cover max_paise")
        return self


class Shops(Settings):
    popularity_sigma: Weight
    favourites: Count
    favourite_share: Share
    app_share: Share


class Category(Settings):
    weight: Weight
    shop_weight: Weight
    median_paise: Paise
    sigma: Weight
    online_share: Share
    rounding: Annotated[Weights, Field(min_length=3, max_length=3)]


class Network(Settings):
    mobile_addresses: Count
    home_share: Share


class Festival(Settings):
    start_day: Annotated[int, Field(ge=0)]
    days: Count
    factor: Positive

    @property
    def end_day(self) -> int:
        return self.start_day + self.days


class NewCards(Settings):
    share: Share


class SecondDevice(Settings):
    share: Share
    use: Share


class Households(Settings):
    share: Share
    size: Annotated[CountRange, AfterValidator(_at_least_two)]
    use: Share


class NewPhone(Settings):
    share: Share


class Hostels(Settings):
    count: Annotated[int, Field(ge=0)]
    size: CountRange


class Travel(Settings):
    share: Share
    days: CountRange
    amount_factor: Positive
    activity_factor: Positive


class FirstLarge(Settings):
    share: Share
    times_usual: PositiveRange
    categories: Annotated[tuple[str, ...], Field(min_length=1)]


class Shipping(Settings):
    differs_share: Share
    festival_differs_share: Share


class Subscriptions(Settings):
    share: Share
    count: CountRange
    weekly_share: Share
    weekly_days: Count
    monthly_days: Count
    delay_minutes: Count
    category: str
    prices_paise: Annotated[tuple[Paise, ...], Field(min_length=1)]


class Bursts(Settings):
    share: Share
    size: Annotated[CountRange, AfterValidator(_at_least_two)]
    minutes: Count


class CardChecks(Settings):
    share: Share
    prices_paise: Annotated[tuple[Paise, ...], Field(min_length=1)]


FRAUD_TYPES = ("F1", "F2", "F3", "F4", "F5", "F6", "F7", "F8")
NEW_TYPES = ("F7", "F8")


class Spree(Settings):
    """Some payments with one card in a short time."""

    payments: CountRange
    within_hours: Positive
    times_usual: Positive
    sigma: Weight
    shipping_differs: Share


class CardTesting(Settings):
    cards: CountRange
    gap_seconds: PositiveRange
    second_test_share: Share
    tiny_share: Share
    check_share: Share
    tiny_median_paise: Paise
    tiny_sigma: Weight


class CashOut(Spree):
    after_hours: PositiveRange


class Ring(Settings):
    devices: CountRange
    cards: CountRange
    merchants: CountRange
    days: CountRange
    payments: CountRange
    within_hours: Positive
    times_usual: Positive
    shipping_differs: Share


class Drain(Settings):
    days: Count
    every_days: CountRange
    start_within_days: Count
    median_paise: Paise
    sigma: Weight


class Compromised(Spree):
    cards: CountRange
    used_within_days: Count
    after_days: PositiveRange


class Fraud(Settings):
    rate: Annotated[float, Field(ge=0, lt=1)]
    new_types: bool
    new_types_from_day: Annotated[int, Field(ge=0)]
    copy_share: Share
    mobile_share: Share
    stopped_share: Annotated[float, Field(ge=0, lt=1)]
    more_share: Share
    more_max: Annotated[int, Field(ge=0)]
    more_minutes: PositiveRange
    mix: dict[str, Weight]
    takeover: Spree
    same_device: Spree
    testing: CardTesting
    cash_out: CashOut
    ring: Ring
    drain: Drain
    compromised: Compromised

    @property
    def shares(self) -> dict[str, float]:
        """The share of each type in this world. They add up to 1."""
        kept = {k: v for k, v in self.mix.items() if self.new_types or k not in NEW_TYPES}
        return {kind: weight / sum(kept.values()) for kind, weight in kept.items()}

    @model_validator(mode="after")
    def _mix(self) -> Self:
        if tuple(self.mix) != FRAUD_TYPES:
            raise ValueError(f"mix needs a share for each of {', '.join(FRAUD_TYPES)}, in order")
        if sum(weight for kind, weight in self.mix.items() if kind not in NEW_TYPES) <= 0:
            raise ValueError("at least one type that is not new needs a share above zero")
        if self.mix["F4"] > 0 and self.mix["F3"] == 0:
            raise ValueError("F4 follows F3, so it needs F3")
        return self


class FraudsterReactions(Settings):
    give_up: Share
    retry_minutes: PositiveRange
    max_retries: Annotated[int, Field(ge=0)]
    lower_share: Share
    other_shop_share: Share
    lower_to: ShareRange
    more_times: PositiveRange

    @model_validator(mode="after")
    def _changes(self) -> Self:
        if self.lower_share + self.other_shop_share > 1:
            raise ValueError("lower_share and other_shop_share must not add up to more than 1")
        return self


class CustomerReactions(Settings):
    retry: Share
    retry_minutes: Count
    blocks_to_stop: Count
    blocks_within_days: Count
    stop_days: Count


class Reactions(Settings):
    fraudster: FraudsterReactions
    customer: CustomerReactions


class Labels(Settings):
    report_curve: Annotated[tuple[tuple[Positive, Share], ...], Field(min_length=1)]
    overturned_share: Share
    overturned_days: PositiveRange

    @model_validator(mode="after")
    def _curve(self) -> Self:
        if any(a[0] >= b[0] or a[1] > b[1] for a, b in pairwise(self.report_curve)):
            raise ValueError("report_curve must rise")
        if self.report_curve[-1][1] != 1:
            raise ValueError("report_curve must end at a share of 1")
        return self


class Schedule(Settings):
    rules_days: Count
    retrain_every_days: Count


class TestWorlds(Settings):
    __test__ = False  # not a pytest class

    vary: Annotated[float, Field(ge=0, lt=1)]


class Accept(Settings):
    payments_per_day: PositiveRange
    median_paise: PaiseRange
    small_paise: Paise
    small_share: ShareRange
    relative_miss: Share
    fraud_rate: ShareRange
    loop_seconds: Count
    loop_megabytes: Count


class SimConfig(Settings):
    """Every setting of one world. The seed is separate."""

    world: WorldSize
    cities: Cities
    customers: Customers
    activity: Activity
    amounts: Amounts
    shops: Shops
    categories: Annotated[dict[str, Category], Field(min_length=1)]
    network: Network
    festivals: tuple[Festival, ...]
    new_cards: NewCards
    second_device: SecondDevice
    households: Households
    new_phone: NewPhone
    hostels: Hostels
    travel: Travel
    first_large: FirstLarge
    shipping: Shipping
    subscriptions: Subscriptions
    bursts: Bursts
    card_checks: CardChecks
    fraud: Fraud
    labels: Labels
    reactions: Reactions
    test_worlds: TestWorlds
    schedule: Schedule
    accept: Accept

    @property
    def online_share(self) -> float:
        """The expected share of ordinary payments that are online."""
        kinds = self.categories.values()
        return sum(k.weight * k.online_share for k in kinds) / sum(k.weight for k in kinds)

    @property
    def subscriptions_per_card_day(self) -> float:
        """The expected subscription payments of a card on a day when it exists."""
        plans = self.subscriptions
        weekly, monthly = plans.weekly_share, 1 - plans.weekly_share
        rate = weekly / plans.weekly_days + monthly / plans.monthly_days
        return plans.share * (plans.count[0] + plans.count[1]) / 2 * rate

    @property
    def subscriptions_per_day(self) -> float:
        # New cards arrive evenly, so on average they are there for half of the world.
        present = 1 - self.new_cards.share / 2
        return self.world.cards * present * self.subscriptions_per_card_day

    @property
    def shipped_share(self) -> float:
        """The expected share of all payments that could go to another city."""
        regular = self.subscriptions_per_day / self.world.payments_per_day
        return self.online_share * (1 - regular) * (1 - self.card_checks.share)

    @model_validator(mode="after")
    def _categories(self) -> Self:
        _some_weight(tuple(kind.weight for kind in self.categories.values()))
        _some_weight(tuple(kind.shop_weight for kind in self.categories.values()))
        named = {*self.first_large.categories, self.subscriptions.category}
        if unknown := named - set(self.categories):
            raise ValueError(f"unknown categories: {sorted(unknown)}")
        # One online shop and one other shop for each category, so every payment finds a shop.
        if self.world.merchants < 2 * len(self.categories):
            raise ValueError("there must be at least two merchants for each category")
        return self

    @model_validator(mode="after")
    def _addresses(self) -> Self:
        if self.network.mobile_addresses < len(self.cities.tiers):
            raise ValueError("each city needs a mobile address")
        return self

    @model_validator(mode="after")
    def _money(self) -> Self:
        prices = [kind.median_paise for kind in self.categories.values()]
        prices += [*self.subscriptions.prices_paise, *self.card_checks.prices_paise]
        if min(prices) < self.amounts.min_paise or max(prices) > self.amounts.max_paise:
            raise ValueError("every price must lie between min_paise and max_paise")
        return self

    @model_validator(mode="after")
    def _people(self) -> Self:
        # A card is in a hostel or in a family, never both.
        in_hostels = self.hostels.count * self.hostels.size[1]
        in_families = self.households.share * self.world.cards + self.households.size[1]
        if self.households.share == 0:
            in_families = 0
        if in_hostels + in_families > self.world.cards:
            raise ValueError("hostels and households need more cards than the world has")
        return self

    @model_validator(mode="after")
    def _festivals(self) -> Self:
        if any(first.end_day > second.start_day for first, second in pairwise(self.festivals)):
            raise ValueError("festivals must be in order and must not overlap")
        if self.festivals and self.festivals[-1].end_day > self.world.days:
            raise ValueError("festivals must end before the world does")
        return self

    @model_validator(mode="after")
    def _volume(self) -> Self:
        if self.subscriptions_per_day >= self.world.payments_per_day:
            raise ValueError("subscriptions alone exceed payments_per_day")
        return self

    @model_validator(mode="after")
    def _new_types(self) -> Self:
        if self.fraud.new_types and self.fraud.new_types_from_day >= self.world.days:
            raise ValueError("new_types_from_day must lie inside the world")
        return self

    @model_validator(mode="after")
    def _shipping(self) -> Self:
        highest = max(self.shipping.differs_share, self.shipping.festival_differs_share)
        if highest > self.shipped_share:
            raise ValueError("differs_share is above the share of payments that ship")
        return self


class Seeds(Settings):
    development: Annotated[
        tuple[Annotated[int, Field(ge=0, lt=2**63)], ...], Field(min_length=6, max_length=6)
    ]

    @model_validator(mode="after")
    def _differ(self) -> Self:
        if len(set(self.development)) != len(self.development):
            raise ValueError("seeds must differ")
        return self


def _read(path: Path) -> dict[str, Any]:
    return tomllib.loads(path.read_text(encoding="utf-8"))


def _merge(base: Mapping[str, Any], changes: Mapping[str, Any]) -> dict[str, Any]:
    """Return base with changes on top. Tables merge key by key. Anything else is replaced."""
    merged = dict(base)
    for key, value in changes.items():
        old = merged.get(key)
        both_tables = isinstance(old, Mapping) and isinstance(value, Mapping)
        merged[key] = _merge(old, value) if both_tables else value  # type: ignore[arg-type]
    return merged


def parse_config(settings: Mapping[str, Any]) -> SimConfig:
    # Strict validation accepts a list for a tuple only from JSON. TOML has no tuples.
    return SimConfig.model_validate_json(json.dumps(settings))


def load_config(
    overrides: Mapping[str, Any] | None = None, path: Path = CONFIG_DIR / "sim.toml"
) -> SimConfig:
    """Return the settings of one world: the file, with this world's overrides on top."""
    return parse_config(_merge(_read(path), overrides or {}))


def load_world(name: str) -> SimConfig:
    """Return "full", the plain settings, or a world with overrides in config/worlds/."""
    return load_config(None if name == "full" else _read(CONFIG_DIR / "worlds" / f"{name}.toml"))


def load_seeds(path: Path = CONFIG_DIR / "seeds.toml") -> Seeds:
    return Seeds.model_validate_json(json.dumps(_read(path)))
