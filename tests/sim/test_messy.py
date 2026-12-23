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
    online = owners[payments.card] & (payments.channel != IN_SHOP)
    assert close(payments.second_device[online].sum(), online.sum(), 0.35)
    # In a shop the customer pays with a phone.
    assert not payments.second_device[payments.channel == IN_SHOP].any()
    assert np.unique(payments.device[payments.second_device]).size <= owners.sum()
