from dataclasses import fields, replace

import numpy as np
import pytest

from sim.clock import DAY, HOUR
from sim.payments import IN_SHOP, Payments, plan_payments
from sim.shops import ONLINE
from sim.world import World, build_world
from tests.sim.worlds import small


def same(first: Payments, second: Payments) -> bool:
    return all(
        np.array_equal(getattr(first, field.name), getattr(second, field.name))
        for field in fields(Payments)
    )


def test_the_same_seed_gives_the_same_payments() -> None:
    config = small(200, 30)
    first, second, other = (plan_payments(build_world(config, seed)) for seed in (5, 5, 6))
    assert same(first, second)
    assert not same(first, other)


def test_changing_one_card_leaves_every_other_card_alone() -> None:
    world = build_world(small(300, 30), seed=1)
    before = plan_payments(world)
    busiest = max(world.cards, key=lambda card: card.sessions_per_day)
    changed = replace(
        busiest, sessions_per_day=busiest.sessions_per_day * 3, amount_factor=9.0, city=0
    )
    cards = tuple(changed if card is busiest else card for card in world.cards)
    after = plan_payments(replace(world, cards=cards))
    others = before.where(before.card != busiest.number)
    assert len(others) > 0
    assert same(others, after.where(after.card != busiest.number))
    assert not same(before, after)


def test_amounts_are_whole_paise_within_limits(world: World, payments: Payments) -> None:
    limits = np.array([card.limit_paise for card in world.cards])
    assert payments.amount_paise.dtype == np.int64
    assert payments.amount_paise.min() >= 1
    assert payments.amount_paise.max() <= 100_000_000
    assert (payments.amount_paise <= limits[payments.card]).all()


def test_payments_do_not_pile_up_at_the_limit(world: World, payments: Payments) -> None:
    limits = np.array([card.limit_paise for card in world.cards])
    assert np.mean(payments.amount_paise == limits[payments.card]) < 0.0001


def test_no_payment_before_its_card_starts_or_after_the_end(
    world: World, payments: Payments
) -> None:
    opened = np.array([card.opened_ms for card in world.cards])
    assert (payments.time_ms >= opened[payments.card]).all()
    assert payments.time_ms.min() >= 0
    assert payments.time_ms.max() < 120 * DAY


def test_new_cards_do_pay(world: World, payments: Payments) -> None:
    new = np.array([card.is_new for card in world.cards])
    assert np.unique(payments.card[new[payments.card]]).size > 0.7 * new.sum()


def test_the_volume_reaches_its_target(world: World, payments: Payments) -> None:
    """Activity is uneven, so the mean of 4,000 cards has a standard error near 3%. Allow four."""
    assert len(payments) / 120 == pytest.approx(world.config.world.payments_per_day, rel=0.12)


def test_festivals_double_the_volume(world: World, payments: Payments) -> None:
    daily = np.bincount(payments.time_ms // DAY, minlength=120).astype(float)
    weekly = np.array(world.config.activity.weekday_weights)
    daily /= weekly[np.arange(120) % 7]
    festive = np.zeros(120, dtype=bool)
    for festival in world.config.festivals:
        festive[festival.start_day : festival.end_day] = True
    # 4 days of about 5,300 payments have a standard error near 1%. The rest is subscriptions,
    # which do not grow in a festival.
    assert 1.85 < daily[festive].mean() / daily[~festive].mean() < 2.1


def test_nights_are_quiet_and_evenings_busy(payments: Payments) -> None:
    hours = np.bincount(payments.time_ms // HOUR % 24, minlength=24) / len(payments)
    assert hours[2:5].max() < 0.01
    assert hours[18:22].min() > 0.055


def test_online_payments_go_to_online_shops(world: World, payments: Payments) -> None:
    places = world.merchants.place[payments.merchant]
    assert ((places == ONLINE) == (payments.channel != IN_SHOP)).all()
    assert (world.merchants.category[payments.merchant] == payments.category).all()


def test_customers_return_to_favourite_shops() -> None:
    """Count payments at a shop the card uses more than once, with favourites and without."""
    shares = []
    for favourite_share in (0.7, 0.0):
        config = small(300, 60, {"shops": {"favourite_share": favourite_share}})
        payments = plan_payments(build_world(config, seed=1))
        pairs = np.stack([payments.card, payments.merchant])
        _, visits = np.unique(pairs, axis=1, return_counts=True)
        shares.append(visits[visits > 1].sum() / visits.sum())
    assert shares[0] > shares[1] + 0.1


def test_payment_numbers_are_unique(payments: Payments) -> None:
    names = np.stack([payments.card, payments.source, payments.session, payments.position])
    assert np.unique(names, axis=1).shape[1] == len(payments)


def test_a_misspelt_field_is_an_error() -> None:
    with pytest.raises(AssertionError, match="unknown fields"):
        Payments.of(1, amount=5)


def test_a_burst_may_run_past_the_end_of_the_world() -> None:
    late = {"hour_weights": [0] * 23 + [1], "hour_shift_hours": 0}
    config = small(300, 8, {"activity": late, "bursts": {"share": 1.0, "minutes": 60}})
    payments = plan_payments(build_world(config, seed=1))
    assert payments.time_ms.max() < 8 * DAY
    last_session = payments.time_ms >= 8 * DAY - HOUR
    assert last_session.any()


def test_removing_a_behaviour_leaves_other_cards_alone() -> None:
    """Without trips, only the travellers change. Each behaviour has streams of its own."""
    world = build_world(small(400, 30), seed=1)
    without = build_world(small(400, 30, {"travel": {"share": 0.0}}), seed=1)
    travellers = [card.number for card in world.cards if card.trip is not None]
    assert travellers
    before, after = plan_payments(world), plan_payments(without)
    stayed = before.where(~np.isin(before.card, travellers))
    assert same(stayed, after.where(~np.isin(after.card, travellers)))
