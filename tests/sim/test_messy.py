"""Each kind of messy behaviour must exist at about its configured rate.

`close` allows four standard errors for the number of cards or payments in this world.
"""

import numpy as np

from sim.clock import DAY, MINUTE
from sim.payments import IN_SHOP, SHOPPING, Payments
from sim.shops import Bools
from sim.world import World
from tests.sim.worlds import close


def online_shopping(payments: Payments) -> Bools:
    """Subscriptions are left out, because they always charge the phone."""
    found: Bools = (payments.channel != IN_SHOP) & ~payments.subscription
    return found


def test_second_devices(world: World, payments: Payments) -> None:
    owners = np.array([card.has_second_device for card in world.cards])
    assert close(owners.sum(), len(owners), 0.25)
    assert owners[payments.card[payments.second_device]].all()
    # A family has one more device, so count the cards outside families.
    alone = np.array([card.household is None for card in world.cards])
    online = (owners & alone)[payments.card] & online_shopping(payments)
    assert close((payments.second_device & online).sum(), online.sum(), 0.35)
    # In a shop the customer pays with a phone.
    assert not payments.second_device[payments.channel == IN_SHOP].any()
    assert np.unique(payments.device[payments.second_device]).size <= owners.sum()


def test_families_share_a_device(world: World, payments: Payments) -> None:
    household = np.array([-1 if c.household is None else c.household for c in world.cards])
    in_family = household >= 0
    # The last family can add up to three cards more than needed.
    assert 0 <= in_family.sum() - 0.15 * len(in_family) <= 3
    online = in_family[payments.card] & online_shopping(payments)
    assert close((payments.family_device & online).sum(), online.sum(), 0.35)
    # Each family device serves one family only, and most serve several cards.
    pairs = np.unique(np.stack([payments.device, payments.card])[:, payments.family_device], axis=1)
    assert (world.devices.family(0) + household[pairs[1]] == pairs[0]).all()
    assert np.mean(np.unique(pairs[0], return_counts=True)[1] >= 2) > 0.8


def test_only_family_devices_are_shared(payments: Payments) -> None:
    own = ~payments.family_device
    pairs = np.unique(np.stack([payments.device, payments.card])[:, own], axis=1)
    assert np.unique(pairs[0]).size == pairs.shape[1]


def test_new_phones(world: World, payments: Payments) -> None:
    moments = {c.number: c.new_phone_ms for c in world.cards if c.new_phone_ms is not None}
    assert close(len(moments), len(world.cards), 0.10)
    for card, moment in moments.items():
        assert moment >= world.cards[card].opened_ms
        mine = payments.where(payments.card == card)
        old, new = (
            world.devices.phone(world.cards[card]),
            world.devices.new_phone(world.cards[card]),
        )
        assert (mine.time_ms[mine.device == old] < moment).all()
        assert (mine.time_ms[mine.device == new] >= moment).all()
        assert ((mine.device == new) == mine.new_phone).all()
    assert set(payments.card[payments.new_phone].tolist()) <= set(moments)
    # Changing phone at an even moment leaves about half of these cards' phone payments after it.
    changed = np.isin(payments.card, list(moments))
    on_phone = changed & ~payments.second_device & ~payments.family_device
    assert 0.35 < payments.new_phone[on_phone].mean() < 0.65


def test_a_hostel_shares_one_address(world: World, payments: Payments) -> None:
    assert len(world.hostels) == 2
    for number, hostel in enumerate(world.hostels):
        residents = np.isin(payments.card, hostel.cards)
        address = np.unique(payments.address[residents & payments.hostel_address])
        assert address.tolist() == [world.addresses.home(world.cards[hostel.cards[0]])]
        assert all(world.cards[card].hostel == number for card in hostel.cards)
        # Nearly everyone shows up. A few cards pay only in shops, or hardly at all.
        seen = np.unique(payments.card[payments.address == address[0]])
        assert set(seen.tolist()) <= set(hostel.cards)
        assert len(seen) > 0.85 * len(hostel.cards)


def test_mobile_addresses_serve_many_unrelated_cards(world: World, payments: Payments) -> None:
    mobile = world.addresses.is_mobile(payments.address)
    pairs = np.unique(np.stack([payments.address, payments.card])[:, mobile], axis=1)
    assert np.median(np.unique(pairs[0], return_counts=True)[1]) > 100
    # Payments in shops never come from a home address.
    assert mobile[payments.channel == IN_SHOP].all()


def test_trips(world: World, payments: Payments) -> None:
    trips = {card.number: card.trip for card in world.cards if card.trip is not None}
    assert close(len(trips), len(world.cards), 0.08)
    # A card that starts in the last days has its trip cut short by the end of the world.
    whole = [trip for card, trip in trips.items() if not world.cards[card].is_new]
    assert {trip.end_day - trip.first_day for trip in whole} == set(range(2, 11))
    assert all(trip.first_day < trip.end_day <= 120 for trip in trips.values())
    away = payments.where(payments.travelling)
    assert set(away.card.tolist()) <= set(trips)
    for number, trip in trips.items():
        card = world.cards[number]
        assert trip.city != card.city
        assert trip.first_day >= card.opened_ms // DAY
        mine = away.where(away.card == number)
        assert ((mine.time_ms >= trip.first_day * DAY) & (mine.time_ms < trip.end_day * DAY)).all()
        assert not (mine.address == world.addresses.home(card)).any()
    # A city may have no shop of some kind. Then any other city will do, even the home city.
    homes = np.array([card.city for card in world.cards])[away.card] + 1
    in_shop = away.channel == IN_SHOP
    assert np.mean(world.merchants.place[away.merchant][in_shop] == homes[in_shop]) < 0.01


def test_travellers_spend_more_and_more_often(world: World, payments: Payments) -> None:
    """Over 300 travellers with a few payments a trip, so the tolerances are wide."""
    factors = np.array([card.amount_factor for card in world.cards])[payments.card]
    level = np.log(payments.amount_paise / factors)
    higher = level[payments.travelling].mean() - level[~payments.travelling].mean()
    error = level.std() / np.sqrt(payments.travelling.sum())
    assert abs(higher - np.log(1.6)) < 4 * error
    trips = [(card, card.trip) for card in world.cards if card.trip is not None]
    normal = sum(card.sessions_per_day * (trip.end_day - trip.first_day) for card, trip in trips)
    assert 1.2 < payments.travelling.sum() / normal < 1.9


def test_new_shops_on_trips(world: World, payments: Payments) -> None:
    """The share of payments at a shop the same card also used at home."""
    known = {tuple(p) for p in np.stack([payments.card, payments.merchant]).T[~payments.travelling]}
    away = np.stack([payments.card, payments.merchant]).T[payments.travelling]
    assert np.mean([tuple(pair) in known for pair in away]) < 0.5


def test_first_large_purchases(world: World, payments: Payments) -> None:
    buyers = [card.number for card in world.cards if card.large_purchase_ms is not None]
    assert close(len(buyers), len(world.cards), 0.05)
    large = payments.where(payments.first_large)
    assert large.card.tolist() == buyers  # exactly one each
    usual = np.array([card.usual_paise for card in world.cards])[large.card]
    times = large.amount_paise / usual
    # Rounding to a price moves an amount of this size by at most a few percent.
    assert times.min() > 9.5
    assert times.max() < 41
    # Evenly spread over the logarithm, so the middle is near sqrt(10 * 40) = 20.
    assert 17 < np.median(times) < 23.5
    names = list(world.config.categories)
    assert {names[kind] for kind in large.category} == {"electronics", "travel", "home"}


def test_the_usual_amount_is_the_middle_of_a_cards_payments(
    world: World, payments: Payments
) -> None:
    usual = np.array([card.usual_paise for card in world.cards])
    ratio = payments.amount_paise / usual[payments.card]
    assert 0.8 < np.median(ratio) < 1.25


def in_festival(world: World, payments: Payments) -> Bools:
    days = [d for f in world.config.festivals for d in range(f.start_day, f.end_day)]
    return np.isin(payments.time_ms // DAY, days)


def test_shipping_to_another_city(world: World, payments: Payments) -> None:
    """The target is worked out from the settings, so a tenth of it is allowed for that."""
    festive = in_festival(world, payments)
    for days, target in ((festive, 0.20), (~festive, 0.06)):
        assert abs(payments.shipping_differs[days].mean() / target - 1) < 0.10
    assert not payments.shipping_differs[payments.channel == IN_SHOP].any()


def test_subscriptions(world: World, payments: Payments) -> None:
    plans = payments.where(payments.subscription)
    planned = np.array([card.subscriptions for card in world.cards])
    assert close((planned > 0).sum(), len(planned), 0.20)
    # Every plan of an old card pays within 30 days, so no subscriber is missed.
    alive = np.array([not card.is_new for card in world.cards])
    subscribers = np.unique(plans.card)
    assert set(np.flatnonzero(alive & (planned > 0))) == set(subscribers[alive[subscribers]])
    names, counts = np.unique(np.stack([plans.card, plans.session]), axis=1, return_counts=True)
    per_card = np.unique(names[0], return_counts=True)[1]
    assert set(per_card.tolist()) == {1, 2, 3}
    old = alive[names[0]]
    assert close((counts[old] > 10).sum(), old.sum(), 0.25)  # weekly plans pay 17 or 18 times


def test_each_subscription_is_regular(world: World, payments: Payments) -> None:
    plans = payments.where(payments.subscription)
    prices = world.config.subscriptions.prices_paise
    for name in np.unique(np.stack([plans.card, plans.session]), axis=1).T[:200]:
        one = plans.where((plans.card == name[0]) & (plans.session == name[1]))
        assert len({*one.amount_paise.tolist()}) == len({*one.merchant.tolist()}) == 1
        assert one.amount_paise[0] in prices
        gaps = np.diff(np.sort(one.time_ms)) / DAY
        if len(gaps):
            every = 7 if gaps[0] < 10 else 30
            # The charge comes at most 5 minutes later than planned.
            assert np.abs(gaps - every).max() < 5 / (24 * 60)


def test_bursts(payments: Payments) -> None:
    shopping = payments.where(payments.source == SHOPPING)
    names = np.stack([shopping.card, shopping.session])
    _, session, size = np.unique(names, axis=1, return_inverse=True, return_counts=True)
    assert set(size.tolist()) == {1, 2, 3, 4, 5}
    assert close((size > 1).sum(), len(size), 0.03)
    # A burst is marked as one, even if the end of the world cut it short.
    assert (shopping.burst | (size[session] == 1)).all()

    first = np.full(len(size), np.iinfo(np.int64).max)
    np.minimum.at(first, session, shopping.time_ms)
    assert (shopping.time_ms - first[session]).max() < 10 * MINUTE
    # One person in one place: online, a session never mixes home and the mobile network.
    # Only a session that runs over the midnight when a trip starts or ends may change address.
    online = shopping.channel != IN_SHOP
    pairs = np.unique(np.stack([session, shopping.address])[:, online], axis=1)
    assert pairs.shape[1] - np.unique(pairs[0]).size <= 3


def test_shops_check_cards(payments: Payments) -> None:
    shopping = payments.where(payments.source == SHOPPING)
    checks = shopping.where(shopping.card_check)
    assert close(len(checks), len(shopping), 0.015)
    assert set(checks.amount_paise.tolist()) == {100, 200}
    assert (checks.channel != IN_SHOP).all()
    assert not checks.shipping_differs.any()
    assert len(checks) == payments.card_check.sum()


def test_some_payments_are_small(payments: Payments) -> None:
    """The band that the settings accept. The sampling error is far smaller."""
    assert 0.04 < np.mean(payments.amount_paise < 5_000) < 0.06
