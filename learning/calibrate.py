"""Fits a calibration on payments that are newer than those the model learned from (ML-2).

The newest payments have the fewest reports: a fraud from last week is often not reported yet and
looks genuine. So a reported fraud counts as 1 / (share of reports that arrive by its age), and
not as 1. On average that is the true number of frauds. It can be more than 1, and both ways of
fitting below only need averages. This corrects the calibration, not the training data.
"""

import numpy as np
from scipy.optimize import minimize
from sklearn.isotonic import IsotonicRegression

from engine.scoring.calibration import Beta, Floats, Isotonic, Platt
from learning.delay import ReportDelay
from learning.log import Bools, Ints
from learning.settings import CalibrationKind


def targets(is_reported: Bools, age_ms: Ints, delay: ReportDelay) -> Floats:
    """Return the expected number of frauds that each payment stands for."""
    result: Floats = np.where(is_reported, 1 / delay.share(age_ms), 0.0)
    return result


def _fit_sigmoid(inputs: Floats, target: Floats, start: list[float]) -> list[float]:
    """Return the weights and the shift with the smallest log loss. The weights stay above 0.

    The loss log(1 + e^z) - target * z is convex in z for every target, even one above 1.
    """
    table = np.column_stack([inputs, np.ones(len(target))])

    def loss(weights: Floats) -> tuple[float, Floats]:
        z = table @ weights
        slope = 1 / (1 + np.exp(-np.clip(z, -500, 500))) - target
        value = np.mean(np.logaddexp(0, z) - target * z)
        return float(value), np.asarray(table.T @ slope / len(target))

    bounds = [(0.0, None)] * (table.shape[1] - 1) + [(None, None)]
    options = {"maxiter": 1_000, "ftol": 1e-14, "gtol": 1e-10}
    found = minimize(
        loss, np.array(start), jac=True, bounds=bounds, method="L-BFGS-B", options=options
    )
    return [float(weight) for weight in found.x]


def fit_calibration(kind: CalibrationKind, raw: Floats, target: Floats) -> Platt | Beta | Isotonic:
    if not target.any():
        raise ValueError("a calibration needs at least one reported fraud")
    match kind:
        case "platt":
            slope, shift = _fit_sigmoid(raw[:, None], target, [1.0, 0.0])
            return Platt(slope=slope, shift=shift)
        case "beta":
            pair = np.column_stack([-np.logaddexp(0, -raw), np.logaddexp(0, raw)])
            fraud, genuine, shift = _fit_sigmoid(pair, target, [1.0, 1.0, 0.0])
            return Beta(fraud=fraud, genuine=genuine, shift=shift)
        case "isotonic":
            steps = IsotonicRegression(y_min=0.0, y_max=1.0).fit(raw, target)
            return Isotonic(
                raw=tuple(map(float, steps.X_thresholds_)),
                probability=tuple(map(float, steps.y_thresholds_)),
            )
