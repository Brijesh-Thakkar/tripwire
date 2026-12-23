"""The measures, on cases small enough to work out by hand (TEST-3)."""

import math

import numpy as np
import pytest

from experiments.measure import (
    Scored,
    average_precision,
    card_precision,
    caught_by_type,
    flagged,
    load_model_gates,
    losses_by_band,
    paired_interval,
    tail_log_loss,
    value_caught,
)
from learning.log import DAY

# Two days, five cards. Rows: kind, rupees, day, card, score.
ROWS = [
    ("F1", 1_000, 0, 1, 0.9),
    ("", 200, 0, 2, 0.8),
    ("F3", 10, 0, 3, 0.7),
    ("", 300, 0, 1, 0.1),
    ("", 400, 1, 2, 0.6),
    ("F1", 3_000, 1, 4, 0.5),
    ("", 500, 1, 5, 0.2),
    ("", 600, 1, 5, 0.1),
]
KIND, RUPEES, DAYS, CARD, SCORE = (np.array(column) for column in zip(*ROWS, strict=True))
PAYMENTS = Scored(KIND, RUPEES * 100, DAYS * DAY + 5, CARD, np.ones(8, dtype=np.bool_))


def test_average_precision() -> None:
    # Frauds stand at places 1, 3 and 5 of the list.
    assert average_precision(PAYMENTS, SCORE) == pytest.approx((1 / 1 + 2 / 3 + 3 / 5) / 3)


def test_payments_are_flagged_up_to_the_allowed_false_alarms() -> None:
    assert flagged(PAYMENTS, SCORE, 0.0).tolist() == [True] + [False] * 7
    # One of five genuine payments may be touched.
    assert np.flatnonzero(flagged(PAYMENTS, SCORE, 0.2)).tolist() == [0, 1, 2]
    # Equal scores go together, so here even the first one would be too many.
    assert not flagged(PAYMENTS, np.ones(8), 0.2).any()


def test_value_and_types_caught() -> None:
    assert value_caught(PAYMENTS, SCORE, 0.2) == pytest.approx(1_010 / 4_010)
    assert caught_by_type(PAYMENTS, SCORE, 0.2) == {"F1": [1, 2], "F3": [1, 1]}


def test_card_precision_counts_cards_and_not_payments() -> None:
    # Day 0: cards 1 and 2, one with fraud. Day 1: cards 2 and 4, one with fraud.
    assert card_precision(PAYMENTS, SCORE, 2) == pytest.approx(0.5)
    # Day 0 has only three cards, two of them with fraud. Day 1 has one in three.
    assert card_precision(PAYMENTS, SCORE, 3) == pytest.approx((2 / 3 + 1 / 3) / 2)


def test_predicted_and_actual_loss_in_each_band() -> None:
    half = np.full(8, 0.5)
    bands = losses_by_band(PAYMENTS, half, [30_000, 100_000])
    # Under 300 rupees: 200 and 10. From 300 to under 1,000: 300, 400, 500 and 600. Then the rest.
    assert bands == [[10_500, 1_000], [90_000, 0], [200_000, 400_000]]
    only = losses_by_band(PAYMENTS, half, [30_000, 100_000], PAYMENTS.is_fraud)
    assert only == [[500, 1_000], [0, 0], [200_000, 400_000]]


def test_the_tail_is_chosen_by_the_raw_score() -> None:
    p = np.full(8, 0.25)
    loss = tail_log_loss(PAYMENTS, SCORE, p, 0.25)  # the first two: one fraud, one genuine
    assert loss == pytest.approx(-(math.log(0.25) + math.log(0.75)) / 2)


def test_the_paired_interval() -> None:
    # Mean 2, standard deviation 1, three worlds. The table says t = 4.303 for 2 degrees.
    found = paired_interval([1.0, 2.0, 3.0], 0.95)
    reach = 4.303 / math.sqrt(3)
    assert (found.mean, found.low, found.high) == pytest.approx((2, 2 - reach, 2 + reach), abs=1e-3)
    assert not found.excludes_zero
    assert paired_interval([1.0, 1.1, 0.9], 0.95).excludes_zero


def test_the_gate_of_the_prd() -> None:
    gates = load_model_gates()
    assert (gates.loss_error_max, gates.band_loss_error_max) == (0.10, 0.25)
    assert gates.false_alarm_points == (0.001, 0.005, 0.01)
    assert gates.rules_false_alarms == 0.005
