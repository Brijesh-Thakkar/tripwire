"""The model that decides: one or two sets of trees, averaged, and then calibrated.

The average is taken in log-odds. So the exact contributions of the features (TreeSHAP) can be
averaged in the same way, and still add up to the raw score (WHY-1).
"""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

import numpy as np
import xgboost as xgb
from numpy.typing import NDArray

from engine.features.values import Missing
from engine.scoring.calibration import Beta, Floats, Isotonic, Platt, correct_log_odds

CHUNK = 100_000  # rows at a time, so that scoring a whole world needs little memory


class BadScoreError(Exception):
    """The model returned something that is not a number. The rules must decide (section 10)."""


@dataclass(frozen=True)
class Inputs:
    """How saved feature values become the numbers that the trees see.

    The missing codes -1 and -2 are fine for a tree, which can split each of them off. Only a
    feature that may never lower the risk is different: its constraint would read -1 as "less than
    0" and force "a hub, so unknown" to look safer than "no other card". For these features both
    codes become XGBoost's own missing value, which the constraint does not order. What gets lost,
    the difference between the two codes, is still visible in the other features.
    """

    features: tuple[str, ...]
    increasing: tuple[str, ...]  # those that never lower the risk (ML-9)

    def __post_init__(self) -> None:
        if not set(self.increasing) <= set(self.features):
            raise ValueError("a constraint names a feature that the model does not use")

    def prepare(self, values: NDArray[Any]) -> NDArray[np.float32]:
        table = np.array(values, dtype=np.float32, ndmin=2)  # a copy
        if table.shape[1] != len(self.features):
            raise ValueError(f"expected {len(self.features)} features, not {table.shape[1]}")
        for name in self.increasing:
            column = table[:, self.features.index(name)]
            column[column <= Missing.NO_HISTORY] = np.nan
        return table


@dataclass(frozen=True)
class Part:
    booster: xgb.Booster
    sample_rate: float  # of the genuine payments it was trained on


@dataclass(frozen=True)
class Model:
    inputs: Inputs
    parts: tuple[Part, ...]
    calibration: Platt | Beta | Isotonic

    @property
    def features(self) -> tuple[str, ...]:
        return self.inputs.features

    def raw(self, values: NDArray[Any]) -> Floats:
        """Return the score of each payment in log-odds, before calibration."""
        if len(values) == 0:
            return np.zeros(0)
        chunks = []
        for start in range(0, len(values), CHUNK):
            table = self.inputs.prepare(values[start : start + CHUNK])
            scores = [
                correct_log_odds(
                    np.asarray(part.booster.inplace_predict(table, predict_type="margin")).astype(
                        np.float64
                    ),
                    part.sample_rate,
                )
                for part in self.parts
            ]
            chunks.append(np.mean(scores, axis=0))
        raw: Floats = np.concatenate(chunks)
        return raw

    def probability(self, values: NDArray[Any]) -> Floats:
        """Return the calibrated chance of fraud."""
        raw = self.raw(values)
        if not np.all(np.isfinite(raw)):
            raise BadScoreError("the raw score is not a number")
        return self.calibration.apply(raw)

    def explain(self, values: NDArray[Any]) -> tuple[Floats, Floats]:
        """Return the exact contribution of every feature to the raw score, and the base."""
        table = xgb.DMatrix(self.inputs.prepare(values), nthread=1)
        total = np.zeros((table.num_row(), len(self.features) + 1))
        for part in self.parts:
            contributions = np.asarray(
                part.booster.predict(table, pred_contribs=True, approx_contribs=False)
            ).astype(np.float64)
            contributions[:, -1] = correct_log_odds(contributions[:, -1], part.sample_rate)
            total += contributions / len(self.parts)
        return total[:, :-1], total[:, -1]


def places(features: Sequence[str], names: Sequence[str]) -> list[int]:
    """Return where each feature of a model stands in the full list of the registry."""
    return [names.index(feature) for feature in features]
