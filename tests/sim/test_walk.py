import polars as pl
import pytest
from hypothesis import given
from hypothesis import strategies as st

from sim.clock import DAY, MINUTE
from sim.config import load_world
from sim.payments import plan_payments
from sim.tables import payment_ids, public_table
from sim.walk import minutes
from sim.world import build_world


def test_the_walk_visits_every_payment_once_in_order() -> None:
    world = build_world(load_world("tiny"), seed=1)
    payments = plan_payments(world)
    public = public_table(world, payments, payment_ids(world, payments))
    walked = list(minutes(public, 10))
    assert [minute for minute, _ in walked] == list(range(10 * 24 * 60))
    assert pl.concat([part for _, part in walked]).equals(public)


@given(st.lists(st.integers(0, DAY - 1), max_size=20))
def test_each_payment_is_in_its_own_minute(times: list[int]) -> None:
    table = pl.DataFrame({"time_ms": sorted(times)}, schema={"time_ms": pl.Int64})
    for minute, part in minutes(table, 1):
        assert all(time // MINUTE == minute for time in part["time_ms"])


@pytest.mark.parametrize("times", [[5, 4], [-1], [DAY]])
def test_unsorted_or_outside_payments_are_refused(times: list[int]) -> None:
    with pytest.raises(ValueError, match="sorted by time"):
        next(minutes(pl.DataFrame({"time_ms": times}), 1))
