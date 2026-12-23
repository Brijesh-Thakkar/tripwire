"""Reasons add up exactly, show real values to analysts, and tell customers nothing."""

import numpy as np
import pytest

from engine.features.values import rupees
from engine.scoring.calibration import Platt
from engine.scoring.explain import CUSTOMER_MESSAGE, explain
from engine.scoring.model import BadScoreError, Model
from learning.log import DAY
from learning.recipes import Recipe, TreeParams, every_feature
from learning.settings import load_settings
from learning.train import train
from tests.learning.logs import REGISTRY, make_full_log

SETTINGS = load_settings()
LOG = make_full_log()


@pytest.fixture(scope="module")
def model() -> Model:
    params = TreeParams(
        sample_rate=0.1,
        count=300,
        depth=6,
        rate=0.05,
        min_child_weight=1.0,
        rows=0.8,
        columns=0.6,
        l2=1.0,
    )
    recipe = Recipe(features=every_feature(REGISTRY), method="L2", params=params)
    return train(LOG, recipe, 60 * DAY, REGISTRY, SETTINGS).finished("platt")


def test_contributions_and_base_add_up_to_the_raw_score(model: Model) -> None:
    values = LOG.values[-2_000:]
    contributions, base = model.explain(values)
    assert contributions.shape == (2_000, len(REGISTRY.names))
    assert np.abs(contributions.sum(axis=1) + base - model.raw(values)).max() < 1e-4
    one = explain(model, REGISTRY, LOG.values[-1].tolist(), 5)
    assert one.base + sum(one.contributions) == pytest.approx(one.raw, abs=1e-4)
    assert one.probability == pytest.approx(float(model.probability(LOG.values[-1:])[0]))


def test_an_analyst_reads_the_strongest_reasons_with_real_values(model: Model) -> None:
    riskiest = int(np.argmax(model.raw(LOG.values)))
    values = LOG.values[riskiest].tolist()
    found = explain(model, REGISTRY, values, 5)
    sizes = [abs(reason.contribution) for reason in found.for_analyst]
    assert len(sizes) == 5 and sizes == sorted(sizes, reverse=True)
    assert sizes[0] == max(map(abs, found.contributions))
    for reason in found.for_analyst:
        value = values[REGISTRY.names.index(reason.feature)]
        feature = REGISTRY.by_name[reason.feature]
        if value < 0:
            assert "No usable history" in reason.text
        elif feature.type == "paise":
            assert rupees(int(value)) in reason.text
        assert "{" not in reason.text


def test_every_customer_reads_the_same_words(model: Model) -> None:
    messages = {
        explain(model, REGISTRY, LOG.values[row].tolist(), 5).for_customer for row in range(50)
    }
    assert messages == {CUSTOMER_MESSAGE}
    words = CUSTOMER_MESSAGE.lower()
    assert not any(hint in words for hint in ("fraud", "risk", "device", "amount", "score", "₹"))


def test_a_score_that_is_not_a_number_is_refused(model: Model) -> None:
    class Broken(Model):
        def raw(self, values: object) -> np.ndarray[tuple[int], np.dtype[np.float64]]:
            return np.array([np.nan])

    broken = Broken(model.inputs, model.parts, Platt(slope=1, shift=0))
    with pytest.raises(BadScoreError):
        broken.probability(LOG.values[:1])
    with pytest.raises(BadScoreError):
        explain(broken, REGISTRY, LOG.values[0].tolist(), 5)
