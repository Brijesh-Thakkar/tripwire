import numpy as np
import pytest
from hypothesis import given
from hypothesis import strategies as st

from sim.config import load_config
from sim.prices import ENDS_IN_9, EXACT, ROUND, to_price

AMOUNTS = load_config().amounts
wanted = st.floats(0, 1e12)
limits = st.integers(1, 1_000).map(lambda steps: steps * AMOUNTS.limit_step_paise)
styles = st.sampled_from([ENDS_IN_9, ROUND, EXACT])


def price(amount: float, style: int, limit: int = AMOUNTS.max_paise) -> int:
    result = to_price(np.array([amount]), np.array([style]), AMOUNTS, limit)
    assert result.dtype == np.int64
    return int(result[0])


@given(wanted, styles, limits)
def test_prices_are_whole_paise_within_every_limit(amount: float, style: int, limit: int) -> None:
    assert 1 <= price(amount, style, limit) <= min(limit, 100_000_000)


@given(st.floats(1, 9e7), styles)
def test_prices_stay_near_the_wanted_amount(amount: float, style: int) -> None:
    """At most half a step away: 50 rupees for tags, 250 for the largest round prices."""
    assert abs(price(amount, style) - amount) <= max(900, min(25_000, 0.1 * amount + 500))


@given(st.floats(0, 9e7))
def test_price_tags_end_in_9(amount: float) -> None:
    result = price(amount, ENDS_IN_9)
    assert result % 1_000 == 900
    assert result < 100_000 or result % 10_000 == 9_900


@given(st.floats(0, 9e7))
def test_round_prices_are_multiples_of_their_step(amount: float) -> None:
    step = next(step for top, step in AMOUNTS.round_steps if amount < top)
    result = price(amount, ROUND)
    assert result % step == 0
    assert result > 0


@given(st.integers(1, 100_000_000))
def test_exact_prices_keep_every_paisa(amount: int) -> None:
    assert price(amount, EXACT) == amount


@pytest.mark.parametrize(
    ("amount", "style", "expected"),
    [
        (100, ENDS_IN_9, 900),
        (50_123, ENDS_IN_9, 49_900),
        (131_000, ENDS_IN_9, 129_900),
        (50_123, ROUND, 50_000),
        (1_234_567, ROUND, 1_250_000),
        (50_123.4, EXACT, 50_123),
    ],
)
def test_examples(amount: float, style: int, expected: int) -> None:
    assert price(amount, style) == expected
