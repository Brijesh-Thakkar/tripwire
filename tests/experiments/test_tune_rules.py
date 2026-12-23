"""The search for the rules: costs by hand, few enough false alarms, and never above the limit."""

import numpy as np

from engine.rules import RuleBook, load_rule_book
from experiments.tune_rules import (
    Outcomes,
    Payments,
    best_cut_offs,
    change_points,
    cheapest,
    climb,
    draw_points,
    first_of_day,
    search,
)
from sim.economics import load_economics

ECONOMICS = load_economics()


def make(fits: list[list[int]], rupees: list[int], fraud: list[int], day: list[int]) -> Payments:
    return Payments(
        fits=np.array(fits, dtype=np.bool_),
        amount_paise=np.array(rupees, dtype=np.int64) * 100,
        is_fraud=np.array(fraud, dtype=np.bool_),
        day=np.array(day, dtype=np.int64),
    )


def test_costs_worked_out_by_hand() -> None:
    payments = make([[1], [1]], [1_000, 1_000], [1, 0], [0, 0])
    costs = Outcomes.of(payments, ECONOMICS, "approve")
    # A fraud of 1,000 rupees: the loss and a claim of 300. Refusing a genuine one: 2% and 150.
    assert costs.approve.tolist() == [130_000, 0]
    assert costs.block.tolist() == [0, 17_000]
    # Review: 60, and 10% of 1,300, or 5% of 170 and 20 for the wait.
    assert costs.review.tolist() == [19_000, 8_850]
    assert costs.unanswered.tolist() == [130_000, 2_000]
    assert Outcomes.of(payments, ECONOMICS, "block").unanswered.tolist() == [0, 19_000]


def test_only_the_first_held_payments_of_a_day_are_reviewed() -> None:
    held = np.array([1, 0, 1, 1, 0, 1, 1, 1], dtype=np.bool_)
    day = np.array([3, 3, 3, 3, 4, 4, 4, 4], dtype=np.int64)
    reviewed = first_of_day(held, day, 2)
    assert reviewed.tolist() == [True, False, True, False, False, True, True, False]


def test_the_best_cut_offs_are_found_and_respect_the_limit() -> None:
    # Points 20: three frauds and one genuine payment. Points 10: one fraud, four genuine ones.
    scores = np.array([20, 20, 20, 20, 10, 10, 10, 10, 10] + [0] * 11, dtype=np.int64)
    fraud = [1, 1, 1, 0, 1, 0, 0, 0, 0] + [0] * 11
    payments = make([[0]] * 20, [2_000] * 20, fraud, [0] * 20)
    costs = Outcomes.of(payments, ECONOMICS, "approve")
    hold, block, cost, rate = best_cut_offs(scores, payments, costs, 0, 10, 0.10)
    assert (hold, block) == (20, 20)
    assert rate == 1 / 16
    assert cost == 230_000 + 19_000  # one fraud slips through, one genuine payment is refused
    # With no false alarm allowed, the rules do nothing.
    hold, _, cost, rate = best_cut_offs(scores, payments, costs, 0, 10, 0.0)
    assert (hold, cost, rate) == (30, 4 * 230_000, 0.0)


def test_the_search_is_repeatable_and_starts_with_the_hand_written_points() -> None:
    book: RuleBook = load_rule_book()
    rng = np.random.default_rng(0)
    fraud = rng.random(4_000) < 0.05
    fits = rng.random((4_000, len(book.rules))) < np.where(fraud, 0.4, 0.02)[:, None]
    payments = Payments(fits, rng.integers(100, 10**6, 4_000), fraud, np.repeat(np.arange(40), 100))
    trials = search(book, payments, ECONOMICS, 0.005, 5, 9)
    again = search(book, payments, ECONOMICS, 0.005, 5, 9)
    assert [t.as_dict() for t in trials] == [t.as_dict() for t in again]
    assert trials[0].rules.points == {rule.name: rule.points for rule in book.rules}
    assert all(trial.false_alarm_rate <= 0.005 for trial in trials)
    assert cheapest(trials).cost_paise == min(trial.cost_paise for trial in trials)
    assert cheapest(trials).cost_paise < Outcomes.of(payments, ECONOMICS, "approve").approve.sum()
    for number in range(1, 40):
        points = draw_points(book, 9, number)
        assert all(rule.range[0] <= points[rule.name] <= rule.range[1] for rule in book.rules)


def test_climbing_changes_a_few_points_and_never_ends_worse() -> None:
    book = load_rule_book()
    rng = np.random.default_rng(1)
    fraud = rng.random(4_000) < 0.05
    fits = rng.random((4_000, len(book.rules))) < np.where(fraud, 0.4, 0.02)[:, None]
    payments = Payments(fits, rng.integers(100, 10**6, 4_000), fraud, np.repeat(np.arange(40), 100))
    start = {rule.name: rule.points for rule in book.rules}
    movable = [rule.name for rule in book.rules if not rule.after_refusals]
    trials = climb(book, payments, ECONOMICS, 0.005, start, movable, 25, 9)
    again = climb(book, payments, ECONOMICS, 0.005, start, movable, 25, 9)
    assert [t.as_dict() for t in trials] == [t.as_dict() for t in again]
    assert len(trials) == 26 and trials[0].rules.points == start
    assert len({tuple(t.rules.points.values()) for t in trials}) == 26
    assert cheapest(trials).cost_paise <= trials[0].cost_paise
    assert all(t.false_alarm_rate <= 0.005 for t in trials)
    # The rules about refusals stay as they were.
    fixed = [rule.name for rule in book.rules if rule.after_refusals]
    assert all(t.rules.points[name] == start[name] for t in trials for name in fixed)


def test_a_change_stays_in_its_range_and_moves_one_to_three_rules() -> None:
    book, rng = load_rule_book(), np.random.default_rng(2)
    points = {rule.name: rule.range[0] for rule in book.rules}
    for _ in range(300):
        changed = change_points(book, points, book.names, rng)
        moved = [name for name in book.names if changed[name] != points[name]]
        assert 1 <= len(moved) <= 3
        for rule in book.rules:
            assert rule.range[0] <= changed[rule.name] <= rule.range[1]
            assert changed[rule.name] % book.point_step == 0
        points = changed
