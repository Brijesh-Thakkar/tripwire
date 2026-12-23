"""Both estimates find the true precision of blocks from the few that went through."""

import numpy as np
import pytest

from experiments.exploration import Blocks, Estimate, block_precision

METHODS = ["weighted", "robust"]


def make(seed: int, cards: int, share: float, p: float | None = None) -> Blocks:
    """Would-be blocks, one for each card. Those near the boundary are more often genuine.

    `p` is what the model says, if it is wrong.
    """
    rng = np.random.default_rng(seed)
    near = rng.random(cards) < 0.5
    true_p = np.where(near, share, 0.95)
    fraud = rng.random(cards) < true_p
    e = np.where(near, 0.20, 0.02)
    through = rng.random(cards) < e
    return Blocks(
        card=np.arange(cards),
        p=true_p if p is None else np.full(cards, p),
        chance=e,
        through=through,
        frauds=np.where(through, fraud, 0.0),
        is_fraud=fraud,
    )


def known(blocks: Blocks, method: str) -> Estimate:
    found = block_precision(blocks, 0.95, method)
    assert found is not None
    return found


def test_without_a_payment_that_went_through_there_is_no_estimate() -> None:
    blocks = make(0, 50, 0.4)
    nothing = np.zeros(50, dtype=np.bool_)
    none = Blocks(blocks.card, blocks.p, blocks.chance, nothing, blocks.p * 0, blocks.is_fraud)
    assert block_precision(none, 0.95) is None


@pytest.mark.parametrize("method", METHODS)
def test_the_weights_undo_the_unequal_chances(method: str) -> None:
    blocks = make(0, 60_000, 0.4)
    found = known(blocks, method)
    assert abs(found.error) < 0.02
    assert found.precision.low < found.truth < found.precision.high
    # Without weights the payments near the boundary would count too much.
    assert blocks.is_fraud[blocks.through].mean() < found.truth - 0.1


@pytest.mark.parametrize("method", METHODS)
@pytest.mark.parametrize("p", [0.1, 0.9])
def test_a_wrong_model_does_not_bias_the_estimate(method: str, p: float) -> None:
    errors = [known(make(seed, 3_000, 0.4, p), method).error for seed in range(60)]
    assert abs(np.mean(errors)) < 3 * np.std(errors) / np.sqrt(len(errors))


def test_a_good_model_makes_the_robust_estimate_steadier() -> None:
    spread = {
        method: np.std([known(make(seed, 2_000, 0.4), method).error for seed in range(40)])
        for method in METHODS
    }
    assert spread["robust"] < spread["weighted"]


@pytest.mark.parametrize("method", METHODS)
def test_the_interval_covers_the_truth_about_as_often_as_it_says(method: str) -> None:
    found = [known(make(seed, 3_000, 0.4), method) for seed in range(40)]
    assert sum(one.precision.low <= one.truth <= one.precision.high for one in found) >= 33
