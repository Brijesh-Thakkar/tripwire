"""One world for the tests that only read it. 4,000 cards make rates steady and build in seconds."""

import pytest

from sim.payments import Payments, plan_payments
from sim.world import World, build_world
from tests.sim.worlds import small


@pytest.fixture(scope="session")
def world() -> World:
    return build_world(small(4_000, 120), seed=1001)


@pytest.fixture(scope="session")
def payments(world: World) -> Payments:
    return plan_payments(world)
