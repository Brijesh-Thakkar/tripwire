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
