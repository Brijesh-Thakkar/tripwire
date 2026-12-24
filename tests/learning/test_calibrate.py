"""Each calibration recovers known probabilities, also when most reports are still missing."""

import dataclasses

import numpy as np
import pytest

from engine.economics import load_economics
from engine.scoring.calibration import sigmoid
from learning.calibrate import CalibrationSet, calibration_set, fit_calibration, targets
from learning.delay import ReportDelay
from learning.log import DAY, Labels, Log
from learning.settings import CalibrationKind, load_settings
from tests.learning.logs import make_log

KINDS: list[CalibrationKind] = ["platt", "isotonic", "beta"]
RNG = np.random.default_rng(3)
RAW = RNG.normal(-3, 2, 500_000)  # isotonic regression needs many
TRUE = sigmoid(0.8 * RAW - 0.5)
FRAUD = RNG.random(len(RAW)) < TRUE


@pytest.mark.parametrize("kind", KINDS)
def test_known_probabilities_come_back(kind: CalibrationKind) -> None:
    fitted = fit_calibration(kind, RAW, FRAUD.astype(np.float64)).apply(RAW)
    assert np.abs(fitted - TRUE).mean() < 0.003
    risky = RAW > 0
    assert fitted[risky].mean() == pytest.approx(TRUE[risky].mean(), abs=0.01)
    assert np.all(np.diff(fitted[np.argsort(RAW)]) >= 0)


@pytest.mark.parametrize("kind", KINDS)
def test_missing_reports_are_made_up_for(kind: CalibrationKind) -> None:
    age = RNG.integers(2 * DAY, 14 * DAY, len(RAW))
    delay = ReportDelay(np.concatenate([np.arange(20) / 20, [1.0]]))
    reported = FRAUD & (RNG.random(len(RAW)) < delay.share(age))
    naive = fit_calibration(kind, RAW, reported.astype(np.float64)).apply(RAW)
    fixed = fit_calibration(kind, RAW, targets(reported, age, delay)).apply(RAW)
    assert naive.sum() < 0.5 * FRAUD.sum()
    assert fixed.sum() == pytest.approx(FRAUD.sum(), rel=0.03)
    risky = RAW > 0
    assert fixed[risky].mean() == pytest.approx(TRUE[risky].mean(), abs=0.03)


@pytest.mark.parametrize("kind", ["platt", "beta", "isotonic"])
def test_a_weight_counts_like_repeated_payments(kind: CalibrationKind) -> None:
    rng = np.random.default_rng(4)
    raw = rng.normal(-1, 2, 3_000)
    target = (rng.random(3_000) < 1 / (1 + np.exp(-raw))).astype(np.float64)
    times = rng.integers(1, 6, 3_000)
    one = fit_calibration(kind, raw, target, times.astype(np.float64))
    many = fit_calibration(kind, np.repeat(raw, times), np.repeat(target, times))
    points = np.linspace(-4, 4, 50)
    assert one.apply(points) == pytest.approx(many.apply(points), abs=1e-4)


def test_a_calibration_without_fraud_is_refused() -> None:
    with pytest.raises(ValueError, match="at least one"):
        fit_calibration("platt", RAW, np.zeros(len(RAW)))


LOG, CUT_OFF = make_log(), 60 * DAY


def newest(log: Log = LOG, add_refusals: bool = True) -> CalibrationSet:
    choice, economics = load_settings().calibration, load_economics()
    return calibration_set(
        log, CUT_OFF, choice, economics, correct_delay=True, add_refusals=add_refusals
    )


def test_refused_payments_join_the_calibration_with_their_source() -> None:
    without, found = newest(add_refusals=False), newest()
    assert not without.by_analyst.any() and LOG.approved[without.row].all()
    assert set(found.row) == set(without.row) | set(found.row[found.by_analyst])
    assert found.by_analyst.any() and not LOG.approved[found.row[found.by_analyst]].any()
    assert np.array_equal(found.target[~found.by_analyst], without.target)
    # The analysts of this log refuse 95% of fraud and 5% of the rest. Each refusal counts alike.
    share = set(found.target[found.by_analyst].tolist())
    assert len(share) == 1 and 0 < share.pop() <= 1
    age = CUT_OFF - LOG.time_ms[found.row]
    assert age.min() >= 2 * DAY and age.max() <= 14 * DAY


def test_the_calibration_set_does_not_see_the_future() -> None:
    known = LOG.labels.known_ms <= CUT_OFF
    labels = Labels(*(getattr(LOG.labels, f.name)[known] for f in dataclasses.fields(Labels)))
    approved = np.where(LOG.settled_ms > CUT_OFF, ~LOG.approved, LOG.approved)
    then = newest(dataclasses.replace(LOG, labels=labels, approved=approved))
    now = newest()
    for field in dataclasses.fields(CalibrationSet):
        assert np.array_equal(getattr(then, field.name), getattr(now, field.name))
