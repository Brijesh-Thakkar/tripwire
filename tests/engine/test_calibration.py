"""Known answers for the sampling correction and for each kind of calibration."""

import numpy as np
import pytest
from pydantic import TypeAdapter, ValidationError

from engine.scoring.calibration import (
    Beta,
    Calibration,
    Isotonic,
    Platt,
    correct,
    correct_log_odds,
    log_odds,
    sigmoid,
)


def test_the_correction_on_a_case_worked_out_by_hand() -> None:
    # 100 payments, 1 fraud. Keeping 1 in 9 of the genuine ones leaves 1 fraud and 11 others, so
    # a perfect model says 1/12 on the sample. The truth is 1/100.
    assert correct(np.array([1 / 12]), 1 / 9)[0] == pytest.approx(1 / 100)
    assert correct(np.array([0.0, 1.0]), 0.1) == pytest.approx([0.0, 1.0])
    assert correct(np.array([0.3]), 1.0)[0] == pytest.approx(0.3)


@pytest.mark.parametrize("rate", [0.02, 0.1, 1.0])
def test_the_correction_is_one_constant_in_log_odds(rate: float) -> None:
    sampled = np.linspace(0.001, 0.999, 99)
    both = sigmoid(correct_log_odds(log_odds(sampled), rate))
    assert np.allclose(both, correct(sampled, rate))


def test_each_kind_applies_its_formula() -> None:
    raw = np.array([-3.0, 0.0, 2.0])
    assert np.allclose(Platt(slope=1, shift=0).apply(raw), sigmoid(raw))
    # Beta with equal weights is Platt.
    beta = Beta(fraud=0.7, genuine=0.7, shift=-1.0)
    assert np.allclose(beta.apply(raw), Platt(slope=0.7, shift=-1.0).apply(raw))
    s = sigmoid(raw)
    z = 2 * np.log(s) - 0.5 * np.log(1 - s) + 0.3
    assert np.allclose(Beta(fraud=2, genuine=0.5, shift=0.3).apply(raw), sigmoid(z))
    steps = Isotonic(raw=(-1.0, 1.0), probability=(0.1, 0.5))
    assert np.allclose(steps.apply(raw), [0.1, 0.3, 0.5])


def test_a_probability_is_never_0_or_1() -> None:
    raw = np.array([-1e6, 1e6])
    for kind in (
        Platt(slope=1, shift=0),
        Beta(fraud=1, genuine=1, shift=0),
        Isotonic(raw=(0.0, 1.0), probability=(0.0, 1.0)),
    ):
        low, high = kind.apply(raw)
        assert 0 < low < 1e-5 and 1 - 1e-5 < high < 1


def test_values_that_would_turn_the_order_around_are_refused() -> None:
    adapter: TypeAdapter[Platt | Beta | Isotonic] = TypeAdapter(Calibration)
    good = Isotonic(raw=(0.0, 1.0), probability=(0.1, 0.1))
    assert adapter.validate_json(good.model_dump_json()) == good
    for bad in (
        '{"kind": "platt", "slope": -1.0, "shift": 0.0}',
        '{"kind": "platt", "slope": NaN, "shift": 0.0}',
        '{"kind": "beta", "fraud": 1.0, "genuine": -0.1, "shift": 0.0}',
        '{"kind": "isotonic", "raw": [0.0, 1.0], "probability": [0.2, 0.1]}',
        '{"kind": "isotonic", "raw": [1.0, 0.0], "probability": [0.1, 0.2]}',
        '{"kind": "isotonic", "raw": [0.0], "probability": [0.1, 0.2]}',
        '{"kind": "other"}',
    ):
        with pytest.raises(ValidationError):
            adapter.validate_json(bad)
