import numpy as np
import pytest
from hypothesis import given
from hypothesis import strategies as st

from sim.config import load_config
from sim.shops import ONLINE, Merchants, ShopFinder, build_merchants, choose
from sim.streams import Streams

CONFIG = load_config()
CATEGORIES = len(CONFIG.categories)
CITIES = len(CONFIG.cities.tiers)

almost_one = np.nextafter(1.0, 0.0)
uniforms = st.floats(0, 1, exclude_max=True) | st.just(float(almost_one))


@pytest.fixture(scope="module")
def merchants() -> Merchants:
    return build_merchants(CONFIG, Streams(1))


@given(st.lists(st.floats(0, 1e6), min_size=1).filter(lambda w: sum(w) > 0), uniforms)
def test_choose_never_picks_a_zero_weight(weights: list[float], uniform: float) -> None:
    position = choose(np.array(weights), np.array([uniform]))[0]
    assert weights[position] > 0


def test_choose_follows_the_weights() -> None:
    evenly = (np.arange(1_000) + 0.5) / 1_000
    assert np.bincount(choose(np.array([1.0, 0.0, 3.0]), evenly)).tolist() == [250, 0, 750]


def test_every_category_has_an_online_shop_and_another(merchants: Merchants) -> None:
    for category in range(CATEGORIES):
        places = merchants.place[merchants.category == category]
        assert (places == ONLINE).any()
        assert (places != ONLINE).any()


def test_one_merchant_does_not_depend_on_how_many_there_are(merchants: Merchants) -> None:
    fewer = build_merchants(load_config({"world": {"merchants": 100}}), Streams(1))
    assert np.array_equal(fewer.popularity, merchants.popularity[:100])
    assert np.array_equal(fewer.category, merchants.category[:100])


def test_popularity_is_uneven(merchants: Merchants) -> None:
    """With sigma 1.2, theory puts 47% of the total in the top tenth: Phi(1.2 - 1.2816)."""
    ranked = np.sort(merchants.popularity)[::-1]
    assert 0.35 < ranked[:150].sum() / ranked.sum() < 0.60


@given(
    st.integers(0, CATEGORIES - 1),
    st.integers(0, CITIES),
    st.lists(uniforms, min_size=1, max_size=5),
)
def test_finder_returns_the_right_kind_of_shop(
    category: int, place: int, draws: list[float]
) -> None:
    merchants = build_merchants(load_config({"world": {"merchants": 60}}), Streams(3))
    finder = ShopFinder(merchants, CATEGORIES, CITIES)
    cells = np.full(len(draws), category), np.full(len(draws), place)
    found = finder.find(*cells, np.array(draws))
    assert (merchants.category[found] == category).all()
    # A city without such a shop sends the customer to another city, never online.
    assert ((merchants.place[found] == ONLINE) == (place == ONLINE)).all()
    here = (merchants.category == category) & (merchants.place == place)
    if here.any():
        assert (merchants.place[found] == place).all()
