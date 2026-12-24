"""Training: repeatable, blind to the future, within the limits, and right about directions."""

import dataclasses

import numpy as np
import pytest
from sklearn.metrics import average_precision_score

from engine.scoring.model import Model
from learning.log import DAY, Labels, Log
from learning.logistic import LinearModel, Table
from learning.recipes import (
    LineParams,
    Method,
    Recipe,
    TreeParams,
    draw_line,
    draw_trees,
    every_feature,
    request_only,
    without_links,
)
from learning.settings import MAX_DEPTH, MAX_TREES, load_settings
from learning.train import Trained, train
from tests.learning.logs import REGISTRY, make_full_log

SETTINGS = load_settings()
LOG = make_full_log()
TREES = TreeParams(
    sample_rate=0.1,
    count=40,
    depth=4,
    rate=0.15,
    min_child_weight=2.0,
    rows=0.9,
    columns=0.8,
    l2=1.0,
)
LINE = LineParams(sample_rate=0.1, penalty=10.0)
CUT_OFF = 60 * DAY


def fit(log: Log = LOG, method: Method = "L2", params: TreeParams | LineParams = TREES) -> Trained:
    recipe = Recipe(features=every_feature(REGISTRY), method=method, params=params)
    return train(log, recipe, CUT_OFF, REGISTRY, SETTINGS)


@pytest.fixture(scope="module")
def trained() -> Trained:
    return fit()


def future(log: Log = LOG) -> tuple[int, int]:
    return int(np.searchsorted(log.time_ms, CUT_OFF)), len(log.ids)


@pytest.mark.parametrize("params", [TREES, LINE])
def test_the_future_changes_nothing_and_the_same_run_gives_the_same_scores(
    params: TreeParams | LineParams,
) -> None:
    known = LOG.labels.known_ms <= CUT_OFF
    labels = Labels(*(getattr(LOG.labels, f.name)[known] for f in dataclasses.fields(Labels)))
    values = LOG.values.copy()
    values[LOG.time_ms > CUT_OFF] = 7
    then = dataclasses.replace(LOG, labels=labels, values=values)
    first, second = fit(params=params), fit(then, params=params)
    assert first.data_sha256 == second.data_sha256
    assert np.array_equal(first.raw(LOG, *future()), second.raw(LOG, *future()))
    assert first.calibrations == second.calibrations


@pytest.mark.parametrize("params", [TREES, LINE])
def test_both_kinds_of_model_find_the_signal(params: TreeParams | LineParams) -> None:
    start, stop = future()
    reported = np.zeros(len(LOG.ids), dtype=np.bool_)
    reported[LOG.labels.row[~LOG.labels.by_analyst]] = True
    score = fit(params=params).raw(LOG, start, stop)
    found = average_precision_score(reported[start:stop], score)
    assert found > 5 * reported[start:stop].mean()


def test_l2_averages_one_model_for_each_source(trained: Trained) -> None:
    assert [one.source for one in trained.sets] == ["reports", "verdicts"]
    assert isinstance(trained.model, Model) and len(trained.model.parts) == 2
    alone = fit(method="L1")
    assert [one.source for one in alone.sets] == ["reports"]
    assert alone.sets[0].sha256 == trained.sets[0].sha256
    values = LOG.values[-500:]
    parts = [
        dataclasses.replace(trained.model, parts=(part,)).raw(values)
        for part in trained.model.parts
    ]
    assert np.allclose(trained.model.raw(values), (parts[0] + parts[1]) / 2)


def test_ignoring_the_delay_predicts_too_little_fraud() -> None:
    start, stop = future()
    wrong, right = fit(method="L0"), fit(method="L1")
    predicted = [
        one.calibrations["platt"].apply(one.raw(LOG, start, stop)).sum() for one in (wrong, right)
    ]
    assert predicted[0] < 0.85 * predicted[1]


def test_lc_trains_like_l0_and_only_calibrates_in_another_way() -> None:
    start, stop = future()
    wrong, middle, main = (fit(method=method) for method in ("L0", "L0-delay", "LC"))
    assert wrong.data_sha256 == middle.data_sha256 == main.data_sha256
    raw = main.raw(LOG, start, stop)
    assert np.array_equal(raw, wrong.raw(LOG, start, stop))
    # No analyst's refusal is in the training set (LAB-3).
    assert [one.source for one in main.sets] == ["reports"]
    assert LOG.approved[main.sets[0].row].all()
    predicted = [one.calibrations["platt"].apply(raw).sum() for one in (wrong, middle, main)]
    assert predicted[0] < predicted[1] < predicted[2]


def test_what_exploration_let_through_counts_for_all_like_it() -> None:
    """EXP-5. Without exploration nothing changes, not even the hash of the set."""
    plain = fit(method="LC")
    nothing = dataclasses.replace(LOG, chance=np.full(len(LOG.ids), np.nan))
    same = fit(nothing, method="LC")
    assert same.data_sha256 == plain.data_sha256 and same.sets[0].weight is None
    chance = np.full(len(LOG.ids), np.nan)
    chance[::7] = 0.1
    explored = fit(dataclasses.replace(LOG, chance=chance), method="LC")
    weight = explored.sets[0].weight
    assert weight is not None and set(weight.tolist()) == {1.0, 10.0}
    assert (weight == 10).tolist() == (explored.sets[0].row % 7 == 0).tolist()
    assert explored.data_sha256 != plain.data_sha256
    with pytest.raises(ValueError, match="weighted"):
        fit(dataclasses.replace(LOG, chance=chance), method="LC", params=LINE)


def test_a_feature_with_a_certain_direction_never_lowers_the_risk(trained: Trained) -> None:
    rows = np.repeat(LOG.values[-200:], 12, axis=0)
    names = every_feature(REGISTRY)
    assert set(SETTINGS.increasing) <= set(names)
    for name in SETTINGS.increasing:
        table = rows.copy()
        table[:, names.index(name)] = np.tile(np.linspace(0, 60, 12), 200)
        raw = trained.model.raw(table).reshape(200, 12)
        assert np.all(np.diff(raw, axis=1) >= -1e-9), name


def test_a_missing_value_is_not_the_smallest_value(trained: Trained) -> None:
    """In this data a hub (-1) is risky. Reading -1 as less than 0 would forbid learning that."""
    names = every_feature(REGISTRY)
    places = [names.index("device_cards_1d"), names.index("device_cards_7d")]
    none, hub = LOG.values[-500:].copy(), LOG.values[-500:].copy()
    none[:, places], hub[:, places] = 0, -1
    assert trained.model.raw(hub).mean() > trained.model.raw(none).mean() + 0.5
    assert isinstance(trained.model, Model)
    prepared = trained.model.inputs.prepare(hub)
    assert np.isnan(prepared[:, places]).all()
    unconstrained = [n for n in range(len(names)) if names[n] not in SETTINGS.increasing]
    assert np.array_equal(prepared[:, unconstrained], hub[:, unconstrained])


def test_the_limits_of_the_trees() -> None:
    draws = [draw_trees(SETTINGS, trial) for trial in range(SETTINGS.search.trials)]
    assert draws == [draw_trees(SETTINGS, trial) for trial in range(SETTINGS.search.trials)]
    assert len({one.model_dump_json() for one in draws}) == len(draws)
    assert max(one.count for one in draws) + SETTINGS.feedback.count <= MAX_TREES
    assert max(one.depth for one in draws) <= MAX_DEPTH
    lines = {draw_line(SETTINGS, trial).penalty for trial in range(SETTINGS.search.trials)}
    assert len(lines) == SETTINGS.search.trials


def test_which_features_each_model_sees() -> None:
    everything, fewer = every_feature(REGISTRY), without_links(REGISTRY)
    left_out = set(everything) - set(fewer)
    assert {"device_cards_1d", "address_is_hub", "device_reported_card_share"} <= left_out
    assert "merchant_fraud_rate" in fewer and "device_count_1m" in fewer
    assert set(request_only(REGISTRY)) == {
        feature.name for feature in REGISTRY.features if feature.group == "request"
    }


def test_missing_codes_are_not_numbers_for_a_line() -> None:
    names = ("device_cards_1d", "channel")
    values = np.array([[0, 0], [3, 1], [8, 2], [-1, 0], [-1, 1]], dtype=np.float32)
    table = Table(REGISTRY, names, values)
    columns = table.columns(np.array([[-1, 0], [3, 0], [-2, 0]], dtype=np.float32))
    no_history, no_answer, number = columns[:, 0], columns[:, 1], columns[:, 2]
    assert number[0] == number[1] == number[2]  # the median of 0, 3 and 8
    assert no_history[0] > no_history[1] == no_history[2]
    # Never seen in training, so it has no weight.
    assert set(no_answer) == {0.0}
    assert isinstance(fit(params=LINE).model, LinearModel)
