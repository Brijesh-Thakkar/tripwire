"""Each kind of messy behaviour must exist at about its configured rate.

`close` allows four standard errors for the number of cards or payments in this world.
"""

import numpy as np

from sim.payments import IN_SHOP, Payments
from sim.world import World
from tests.sim.worlds import close


def test_second_devices(world: World, payments: Payments) -> None:
    owners = np.array([card.has_second_device for card in world.cards])
    assert close(owners.sum(), len(owners), 0.25)
    assert owners[payments.card[payments.second_device]].all()
    # A family has one more device, so count the cards outside families.
    alone = np.array([card.household is None for card in world.cards])
    online = (owners & alone)[payments.card] & (payments.channel != IN_SHOP)
    assert close((payments.second_device & online).sum(), online.sum(), 0.35)
    # In a shop the customer pays with a phone.
    assert not payments.second_device[payments.channel == IN_SHOP].any()
    assert np.unique(payments.device[payments.second_device]).size <= owners.sum()


def test_families_share_a_device(world: World, payments: Payments) -> None:
    household = np.array([-1 if c.household is None else c.household for c in world.cards])
    in_family = household >= 0
    # The last family can add up to three cards more than needed.
    assert 0 <= in_family.sum() - 0.15 * len(in_family) <= 3
    online = in_family[payments.card] & (payments.channel != IN_SHOP)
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
