"""Fits a calibration on payments that are newer than those the model learned from (ML-2).

The newest payments have the fewest reports: a fraud from last week is often not reported yet and
looks genuine. So a reported fraud counts as 1 / (share of reports that arrive by its age), and
not as 1. On average that is the true number of frauds. It can be more than 1, and both ways of
fitting below only need averages. This corrects the calibration, not the training data.

What an analyst refused never gets a report. Leaving it out while the released payments stay would
remove mostly fraud from the riskiest payments. So LC adds those payments, each as the estimated
share of refusals that are really fraud. They keep their source, and never enter a training set
(LAB-3).
"""

from dataclasses import dataclass

import numpy as np
from scipy.optimize import minimize
from sklearn.isotonic import IsotonicRegression

from engine.economics import Economics, fraud_share_of_refusals
from engine.scoring.calibration import Beta, Floats, Isotonic, Platt
from learning.delay import ReportDelay, estimate_delay
from learning.log import DAY, Bools, Ints, Log
from learning.settings import Calibration, CalibrationKind
from learning.training_set import reported_fraud

IGNORE_DELAY = ReportDelay(np.array([1.0, 1.0]))


def targets(is_reported: Bools, age_ms: Ints, delay: ReportDelay) -> Floats:
    """Return the expected number of frauds that each payment stands for."""
    result: Floats = np.where(is_reported, 1 / delay.share(age_ms), 0.0)
    return result


@dataclass(frozen=True)
class CalibrationSet:
    """The newest payments, and how many frauds each stands for as far as the bank can tell."""

    row: Ints  # places in the log, in order of time
    target: Floats
    by_analyst: Bools  # refused by an analyst. All others were approved
    weight: Floats | None = None  # None: every payment counts once


def analyst_refusals(log: Log, cut_off_ms: int, since_ms: int) -> tuple[Bools, int]:
    """Return which payments made since then analysts had refused, and how many they had seen."""
    labels = log.labels
    known = labels.by_analyst & (labels.known_ms <= cut_off_ms)
    known &= log.time_ms[labels.row] >= since_ms
    refused = np.zeros(len(log.ids), dtype=np.bool_)
    refused[labels.row[known & labels.is_fraud]] = True
    return refused, int(np.count_nonzero(known))


def calibration_set(
    log: Log,
    cut_off_ms: int,
    choice: Calibration,
    economics: Economics,
    *,
    correct_delay: bool,
    add_refusals: bool,
) -> CalibrationSet:
    """Return the payments of the newest days, with what was known about them at the cut-off."""
    age, since = cut_off_ms - log.time_ms, cut_off_ms - choice.days * DAY
    recent = (log.time_ms >= since) & (age >= choice.youngest_days * DAY)
    recent &= log.settled_ms <= cut_off_ms
    refused = np.zeros(len(log.ids), dtype=np.bool_)
    share = 0.0
    if add_refusals:
        refused, reviews = analyst_refusals(log, cut_off_ms, since)
        q, w = economics.analyst_misses, economics.analyst_false_alarms
        share = fraud_share_of_refusals(reviews, int(refused.sum()), q, w)
        refused &= ~log.approved
    row = np.flatnonzero(recent & (log.approved | refused))
    delay = estimate_delay(log, cut_off_ms) if correct_delay else IGNORE_DELAY
    target = targets(reported_fraud(log, cut_off_ms)[row], age[row], delay)
    by_analyst: Bools = refused[row]
    return CalibrationSet(row, np.where(by_analyst, share, target), by_analyst, log.weights(row))


def _fit_sigmoid(
    inputs: Floats, target: Floats, start: list[float], weight: Floats | None = None
) -> list[float]:
    """Return the weights and the shift with the smallest log loss. The weights stay above 0.

    The loss log(1 + e^z) - target * z is convex in z for every target, even one above 1.
    """
    table = np.column_stack([inputs, np.ones(len(target))])
    scale = 1.0 if weight is None else weight * (len(weight) / weight.sum())

    def loss(weights: Floats) -> tuple[float, Floats]:
        z = table @ weights
        slope = 1 / (1 + np.exp(-np.clip(z, -500, 500))) - target
        value = np.mean((np.logaddexp(0, z) - target * z) * scale)
        return float(value), np.asarray(table.T @ (slope * scale) / len(target))

    bounds = [(0.0, None)] * (table.shape[1] - 1) + [(None, None)]
    options = {"maxiter": 1_000, "ftol": 1e-14, "gtol": 1e-10}
    found = minimize(
        loss, np.array(start), jac=True, bounds=bounds, method="L-BFGS-B", options=options
    )
    return [float(weight) for weight in found.x]


def fit_calibration(
    kind: CalibrationKind, raw: Floats, target: Floats, weight: Floats | None = None
) -> Platt | Beta | Isotonic:
    if not target.any():
        raise ValueError("a calibration needs at least one reported fraud")
    match kind:
        case "platt":
            slope, shift = _fit_sigmoid(raw[:, None], target, [1.0, 0.0], weight)
            return Platt(slope=slope, shift=shift)
        case "beta":
            pair = np.column_stack([-np.logaddexp(0, -raw), np.logaddexp(0, raw)])
            fraud, genuine, shift = _fit_sigmoid(pair, target, [1.0, 1.0, 0.0], weight)
            return Beta(fraud=fraud, genuine=genuine, shift=shift)
        case "isotonic":
            steps = IsotonicRegression(y_min=0.0, y_max=1.0).fit(raw, target, weight)
            return Isotonic(
                raw=tuple(map(float, steps.X_thresholds_)),
                probability=tuple(map(float, steps.y_thresholds_)),
            )
