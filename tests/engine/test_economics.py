"""The engine reads the same prices as the scorer, and works out how often a refusal was right."""

import pytest
from hypothesis import given
from hypothesis import strategies as st

from engine.economics import fraud_share_of_refusals, load_economics, share_of
from sim import economics as simulator


def test_the_engine_and_the_scorer_read_the_same_prices() -> None:
    assert load_economics().model_dump() == simulator.load_economics().model_dump()


@given(st.integers(0, 100_000_000), st.floats(0, 1))
def test_shares_are_rounded_as_the_scorer_rounds_them(amount: int, share: float) -> None:
    assert share_of(amount, share) == simulator.share_of(amount, share)


def test_the_share_of_right_refusals_by_hand() -> None:
    # 100 reviews of 20 frauds: 18 refused rightly (q = 10%), and 4 of 80 genuine ones (w = 5%).
    assert fraud_share_of_refusals(100, 22, 0.10, 0.05) == pytest.approx(18 / 22)
    assert fraud_share_of_refusals(100, 0, 0.10, 0.05) == 0
    # Fewer refusals than analysts make by mistake, and more than perfect ones could make.
    assert fraud_share_of_refusals(100, 3, 0.10, 0.05) == 0
    assert fraud_share_of_refusals(10, 10, 0.10, 0.05) == 1


@given(st.integers(1, 500), st.data())
def test_the_share_is_always_a_share(reviews: int, data: st.DataObject) -> None:
    refused = data.draw(st.integers(0, reviews))
    assert 0 <= fraud_share_of_refusals(reviews, refused, 0.1, 0.05) <= 1


def test_impossible_reviews_are_refused() -> None:
    with pytest.raises(ValueError, match="more refusals"):
        fraud_share_of_refusals(3, 4, 0.1, 0.05)
    with pytest.raises(ValueError, match="say nothing"):
        fraud_share_of_refusals(3, 2, 0.5, 0.5)
