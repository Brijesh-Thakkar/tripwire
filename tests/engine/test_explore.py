"""Exploration: rare, small, capped, and never drawn twice for one card on one day."""

import numpy as np
import pytest
from hypothesis import given
from hypothesis import strategies as st

from engine.decisions.explore import NOT_REACHED, Explorer, chance, draw, load_explore_config
from engine.decisions.policy import PolicySettings
from engine.decisions.tune import load_policy_config
from engine.economics import load_economics

CONFIG, KEY = load_explore_config(), b"only for this test, not a secret"
SETTINGS = PolicySettings(
    kind="D2", economics=load_economics(), caution=load_policy_config().caution
)
CHANCE = st.floats(0, 1)


@given(CHANCE, CHANCE, st.floats(0, 0.99))
def test_the_chance_falls_from_20_to_1_percent(one: float, two: float, boundary: float) -> None:
    low, high = sorted((one, two))
    assert 0.01 <= chance(high, boundary, CONFIG) <= chance(low, boundary, CONFIG) <= 0.20 + 1e-12
    assert chance(0.95, boundary, CONFIG) == 0.01
    if boundary < 0.95:
        assert chance(boundary, boundary, CONFIG) == 0.20


def test_draws_are_even_and_need_the_key() -> None:
    found = np.array([draw(KEY, f"crd_{n}", 61) for n in range(20_000)])
    assert abs(found.mean() - 0.5) < 0.01 and abs((found < 0.05).mean() - 0.05) < 0.007
    assert draw(KEY, "crd_1", 61) == draw(KEY, "crd_1", 61)
    assert len({draw(KEY, "crd_1", 61), draw(KEY, "crd_1", 62), draw(KEY * 2, "crd_1", 61)}) == 3
    with pytest.raises(ValueError, match="too short"):
        Explorer(CONFIG, b"short", 1)


def test_trying_again_on_the_same_day_never_helps() -> None:
    explorer = Explorer(CONFIG, KEY, 10**12)
    for card in range(300):
        tries = {explorer.consider(SETTINGS, f"crd_{card}", 7, 0.5, 100_000) for _ in range(20)}
        # The first is covered by the estimate, and the later ones are not.
        assert len({(one.chance, one.through) for one in tries}) == 1
        assert sorted(one.covered for one in tries) == [False, True]


def test_a_later_try_goes_through_only_if_all_before_it_did() -> None:
    """Otherwise its saved chance would be wrong, and the estimate with it."""
    explorer = Explorer(CONFIG, KEY, 10**15)
    for card in range(4_000):
        one, two, three = (
            explorer.consider(SETTINGS, f"crd_{card}", 7, p, 100_000) for p in (0.7, 0.3, 0.9)
        )
        assert one.chance and two.chance and three.chance
        assert one.chance == two.chance > three.chance
        assert one.through == two.through >= three.through


def test_large_amounts_are_never_let_through() -> None:
    explorer = Explorer(CONFIG, KEY, 10**12)
    for card in range(300):
        assert explorer.consider(SETTINGS, f"crd_{card}", 7, 0.2, 500_001) == NOT_REACHED
        assert explorer.consider(SETTINGS, f"crd_{card}", 7, 0.2, 500_000).chance is not None


def test_the_day_stops_at_3_percent_of_the_expected_loss_and_starts_again() -> None:
    explorer = Explorer(CONFIG, KEY, 5_000_000)
    assert explorer.budget_paise == 150_000
    let, covered = 0, 0
    for card in range(3_000):
        before = explorer.spent_paise
        e, through, _ = explorer.consider(SETTINGS, f"crd_{card}", 7, 0.5, 100_000)
        assert (e is None) == (before >= explorer.budget_paise)
        let, covered = let + through, covered + (e is not None)
    # Each is expected to cost 0.5 * 1,300 - 0.5 * 170 = 565 rupees, so the third is the last.
    assert let == 3 and covered < 3_000 and explorer.spent_paise == 3 * 56_500
    assert explorer.consider(SETTINGS, "crd_1", 8, 0.5, 100_000).chance is not None


def test_the_share_that_goes_through_is_the_saved_chance() -> None:
    explorer = Explorer(CONFIG, KEY, 10**15)
    found = [explorer.consider(SETTINGS, f"crd_{n}", 3, 0.6, 50_000) for n in range(20_000)]
    e = found[0].chance
    assert e is not None and abs(np.mean([one.through for one in found]) - e) < 0.01
