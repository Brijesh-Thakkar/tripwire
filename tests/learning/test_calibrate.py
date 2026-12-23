"""Each calibration recovers known probabilities, also when most reports are still missing."""

import numpy as np
import pytest

from engine.scoring.calibration import sigmoid
from learning.calibrate import fit_calibration, targets
from learning.delay import ReportDelay
from learning.log import DAY
from learning.settings import CalibrationKind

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


def test_a_calibration_without_fraud_is_refused() -> None:
    with pytest.raises(ValueError, match="at least one"):
        fit_calibration("platt", RAW, np.zeros(len(RAW)))
