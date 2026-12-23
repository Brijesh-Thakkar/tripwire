"""The weighted estimate finds the true precision of blocks from the few that went through."""

from typing import Any

import numpy as np
import pytest

from experiments.exploration import block_precision


def world(seed: int, cards: int, share: float) -> dict[str, Any]:
    """Would-be blocks, one for each card. Those near the boundary are more often genuine."""
    rng = np.random.default_rng(seed)
    near = rng.random(cards) < 0.5
    fraud = rng.random(cards) < np.where(near, share, 0.95)
    e = np.where(near, 0.20, 0.02)
    through = rng.random(cards) < e
    return {
        "covered": cards,
        "covered_frauds": int(fraud.sum()),
        "by_card": [
            [float(f / c), float(1 / c)] for f, c in zip(fraud[through], e[through], strict=True)
        ],
        "cards_without": int((~through).sum()),
    }


def test_the_weights_undo_the_unequal_chances() -> None:
    worlds = [world(seed, 20_000, 0.4) for seed in range(3)]
    found = block_precision(worlds, 0.95)
    assert abs(found.error) < 0.02
    assert found.precision.low < found.truth < found.precision.high
    # Without weights the payments near the boundary would count too much.
    rows = [one for w in worlds for one in w["by_card"]]
    assert np.mean([y / w for y, w in rows]) < found.truth - 0.1


def test_the_interval_covers_the_truth_about_as_often_as_it_says() -> None:
    hits = 0
    for seed in range(40):
        found = block_precision([world(seed, 1_500, 0.4)], 0.95)
        hits += found.precision.low <= found.truth <= found.precision.high
    assert hits >= 33


def test_a_card_counts_once_however_often_it_pays() -> None:
    found = block_precision(
        [{"covered": 4, "covered_frauds": 2, "by_card": [[10.0, 10.0]], "cards_without": 3}], 0.95
    )
    assert found.truth == 0.5 and found.precision.mean == pytest.approx(1.0)
