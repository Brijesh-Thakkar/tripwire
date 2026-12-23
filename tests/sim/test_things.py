import numpy as np
import pytest

from sim.world import World, build_world
from tests.sim.worlds import small


@pytest.fixture(scope="module")
def world() -> World:
    return build_world(small(1_200, 120), seed=1)


def test_device_numbers_never_clash(world: World) -> None:
    devices = world.devices
    numbers = [
        f(card) for f in (devices.phone, devices.second, devices.new_phone) for card in world.cards
    ]
    numbers += [devices.family(number) for number in range(len(world.households))]
    assert sorted(numbers) == list(range(devices.count))


def test_homes_are_shared_only_by_groups(world: World) -> None:
    homes: dict[int, list[int]] = {}
    for card in world.cards:
        homes.setdefault(world.addresses.home(card), []).append(card.number)
    shared = sorted(tuple(cards) for cards in homes.values() if len(cards) > 1)
    assert shared == sorted(group.cards for group in (*world.hostels, *world.households))


def test_address_numbers_never_clash(world: World) -> None:
    addresses = world.addresses
    homes = np.array([addresses.home(card) for card in world.cards])
    trips = np.array([addresses.on_trip(card) for card in world.cards])
    assert len(np.unique(trips)) == len(trips)
    assert not np.intersect1d(homes, trips).size
    assert not addresses.is_mobile(homes).any()
    assert not addresses.is_mobile(trips).any()
    assert max(homes.max(), trips.max()) < addresses.count


def test_each_mobile_address_serves_one_city(world: World) -> None:
    evenly = (np.arange(1_000) + 0.5) / 1_000
    seen = [
        set(world.addresses.mobile(np.full(1_000, city), evenly).tolist())
        for city in range(len(world.config.cities.tiers))
    ]
    assert all(seen)
    assert sum(len(numbers) for numbers in seen) == len(set().union(*seen)) == 300
    assert world.addresses.is_mobile(np.array(sorted(set().union(*seen)))).all()
