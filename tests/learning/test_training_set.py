"""A training set holds what was known at its cut-off, and nothing else (LAB-2, LAB-3, ML-1)."""

import dataclasses

import numpy as np
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from learning.log import DAY, Labels, Log
from learning.training_set import Rule, TrainingSet, draws, reports_set, verdicts_set
from tests.learning.logs import NAMES, make_log

LOG = make_log()


def reports(log: Log, cut_off: int, rule: Rule = "L1", rate: float = 0.1) -> TrainingSet:
    return reports_set(log, NAMES, cut_off * DAY, cut_off * DAY, rule, 30, rate, seed=9)


def without_later_news(log: Log, cut_off_ms: int) -> Log:
    """Return the log as it was at the cut-off, with everything later deleted or scrambled."""
    known = log.labels.known_ms <= cut_off_ms
    labels = Labels(*(getattr(log.labels, f.name)[known] for f in dataclasses.fields(Labels)))
    future = log.time_ms >= cut_off_ms
    values = log.values.copy()
    values[future] = -99
    approved = np.where(log.settled_ms > cut_off_ms, ~log.approved, log.approved)
    return dataclasses.replace(log, labels=labels, values=values, approved=approved)


@settings(max_examples=25, deadline=None)
@given(st.integers(min_value=5, max_value=80), st.sampled_from(["L0", "L1"]))
def test_nothing_after_the_cut_off_changes_the_set(cut_off: int, rule: Rule) -> None:
    then = without_later_news(LOG, cut_off * DAY)
    assert reports(LOG, cut_off, rule).sha256 == reports(then, cut_off, rule).sha256
    end = cut_off * DAY
    assert verdicts_set(LOG, NAMES, end, end).sha256 == verdicts_set(then, NAMES, end, end).sha256


def test_moving_the_cut_off_back_removes_every_later_label() -> None:
    late, early = reports(LOG, 80), reports(LOG, 40)
    known = dict(zip(LOG.labels.row.tolist(), LOG.labels.known_ms.tolist(), strict=True))
    assert all(known[row] <= 40 * DAY for row in early.row[early.is_fraud].tolist())
    gone = set(late.row[late.is_fraud].tolist()) - set(early.row[early.is_fraud].tolist())
    assert gone and all(known[row] > 40 * DAY for row in gone)
    # Some of these payments were already made on day 40. At that time they had no report.
    already_made = [row for row in gone if LOG.time_ms[row] < 40 * DAY]
    assert already_made and not set(already_made) & set(early.row.tolist())


def test_the_same_definition_gives_the_same_set_and_any_change_another() -> None:
    first = reports(LOG, 60)
    assert first.sha256 == reports(make_log(), 60).sha256
    others = [
        reports(LOG, 61),
        reports(LOG, 60, "L0"),
        reports(LOG, 60, rate=0.2),
        reports(make_log(seed=1), 60),
        reports_set(LOG, NAMES[:2], 60 * DAY, 60 * DAY, "L1", 30, 0.1, 9),
    ]
    assert len({first.sha256, *(other.sha256 for other in others)}) == 6


def test_l0_calls_young_payments_genuine_and_l1_leaves_them_out() -> None:
    wrong, right = reports(LOG, 60, "L0", 1.0), reports(LOG, 60, "L1", 1.0)
    young = LOG.time_ms > 30 * DAY
    assert np.any(~wrong.is_fraud & young[wrong.row])
    assert not np.any(~right.is_fraud & young[right.row])
    assert np.any(right.is_fraud & young[right.row])
    assert set(right.row[right.is_fraud]) == set(wrong.row[wrong.is_fraud])


def test_verdicts_and_reports_are_never_mixed() -> None:
    end = 60 * DAY
    verdicts = verdicts_set(LOG, NAMES, end, end)
    assert (verdicts.source, reports(LOG, 60).source) == ("verdicts", "reports")
    labels = LOG.labels
    judged = labels.row[labels.by_analyst & (labels.known_ms <= end)]
    assert set(verdicts.row) == set(judged)
    # Turning every verdict around changes the one set and leaves the other as it is.
    flipped = dataclasses.replace(labels, is_fraud=labels.is_fraud ^ labels.by_analyst)
    other = dataclasses.replace(LOG, labels=flipped)
    assert reports(other, 60).sha256 == reports(LOG, 60).sha256
    assert np.array_equal(verdicts_set(other, NAMES, end, end).is_fraud, ~verdicts.is_fraud)


def test_blocked_payments_are_not_called_genuine() -> None:
    everything = reports(LOG, 80, "L0", 1.0)
    assert LOG.approved[everything.row].all()


def test_an_overturned_report_counts_as_genuine_from_then_on() -> None:
    log = make_log(200)
    row = int(np.flatnonzero(log.approved & (log.time_ms < 5 * DAY))[0])
    labels = Labels(
        np.array([row, row]),
        np.array([True, False]),
        np.array([False, False]),
        np.array([10 * DAY, 50 * DAY]),
    )
    log = dataclasses.replace(log, labels=labels)
    assert reports(log, 49, rate=1.0).is_fraud.sum() == 1
    after = reports(log, 50, rate=1.0)
    assert after.is_fraud.sum() == 0 and row in after.row


def test_all_fraud_and_a_steady_sample_of_genuine_payments_are_kept() -> None:
    whole, tenth = reports(LOG, 60, rate=1.0), reports(LOG, 60, rate=0.1)
    assert whole.is_fraud.sum() == tenth.is_fraud.sum()
    genuine = (~whole.is_fraud).sum()
    assert abs((~tenth.is_fraud).sum() / genuine - 0.1) < 0.02
    later = reports(LOG, 70, rate=0.1)
    sampled = set(tenth.row[~tenth.is_fraud].tolist())
    now_reported = set(later.row[later.is_fraud].tolist())
    assert sampled - now_reported <= set(later.row.tolist())
    assert not np.array_equal(draws(LOG.ids, 1), draws(LOG.ids, 2))


def test_learning_from_the_future_is_refused() -> None:
    with pytest.raises(ValueError, match="before it happened"):
        verdicts_set(LOG, NAMES, 10 * DAY, 11 * DAY)
