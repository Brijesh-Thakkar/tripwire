"""Tunes the points and the two cut-offs of the hand-written rules (D0) on the development worlds.

The log is the do-nothing run, because no rule exists before it. One trial is one set of points.
Its best cut-offs are then found exactly, just as a model finds its own trees in one trial, so the
baseline is not held back. The lowest true cost wins, among those that touch few enough genuine
payments.

The search has three steps: random points, then small changes around the best of them, and then the
rules about refusals, on the run in which the other rules decide.

Nobody reacts here: a blocked fraudster does not try again, and a thief whose card test is refused
still cashes out. The real cost and the real false-alarm rate come from the closed loop.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

import numpy as np
from numpy.typing import NDArray

from engine.rules import RuleBook, TunedRules
from sim.economics import Economics

Ints = NDArray[np.int64]
Bools = NDArray[np.bool_]
MILLION = 1_000_000


@dataclass(frozen=True)
class Payments:
    """The payments of all worlds, in order of world and time."""

    fits: Bools  # which rules fit
    amount_paise: Ints
    is_fraud: Bools
    day: Ints  # a different number for each day of each world


def share_of(paise: Ints, share: float) -> Ints:
    """Return a share of each amount in whole paise, as sim/economics.py does."""
    result: Ints = (paise * round(share * MILLION) + MILLION // 2) // MILLION
    return result


@dataclass(frozen=True)
class Outcomes:
    """What each payment would cost, in expected whole paise, for each thing that can happen."""

    approve: Ints
    block: Ints
    review: Ints
    unanswered: Ints  # held, but nobody had time

    @staticmethod
    def of(payments: Payments, economics: Economics, last_resort: str) -> "Outcomes":
        amount, fraud = payments.amount_paise, payments.is_fraud
        loss = share_of(amount, economics.loss_share) + economics.claim_paise
        refusal = share_of(amount, economics.lost_income_share) + economics.annoyance_paise
        approve = np.where(fraud, loss, 0)
        block = np.where(fraud, 0, refusal)
        wait = np.where(fraud, 0, economics.waiting_paise)
        missed = share_of(approve, economics.analyst_misses)
        refused = share_of(block, economics.analyst_false_alarms)
        return Outcomes(
            approve=approve,
            block=block,
            review=economics.review_paise + missed + refused + wait,
            unanswered=(approve if last_resort == "approve" else block) + wait,
        )


@dataclass(frozen=True)
class Trial:
    number: int
    rules: TunedRules
    cost_paise: int
    false_alarm_rate: float

    def as_dict(self) -> dict[str, Any]:
        return {
            "trial": self.number,
            **self.rules.model_dump(),
            "cost_paise": self.cost_paise,
            "false_alarm_rate": self.false_alarm_rate,
        }


def first_of_day(held: Bools, day: Ints, slots: int) -> Bools:
    """Say which held payments still get a review, first come, first served."""
    so_far = np.cumsum(held)
    starts = np.flatnonzero(np.diff(day, prepend=day[:1] - 1))
    before = np.zeros(len(day), dtype=np.int64)
    before[starts] = so_far[starts] - held[starts]
    before = np.maximum.accumulate(before)
    result: Bools = held & (so_far - before <= slots)
    return result


def best_cut_offs(
    scores: Ints,
    payments: Payments,
    costs: Outcomes,
    slots: int,
    step: int,
    false_alarms: float,
) -> tuple[int, int, int, float]:
    """Return the cheapest pair of cut-offs with its cost and false-alarm rate."""
    genuine = ~payments.is_fraud
    nothing = int(costs.approve.sum())
    top = (int(scores.max()) // step + 1) * step
    best = (top, top, nothing, 0.0)
    levels = range(top, (int(scores.min()) // step) * step - 1, -step)
    for hold in levels:
        touched = int(np.count_nonzero(genuine & (scores >= hold)))
        rate = touched / max(int(genuine.sum()), 1)
        if rate > false_alarms:
            break
        rows = np.flatnonzero(scores >= hold)
        if not len(rows):
            continue
        some, day = scores[rows], payments.day[rows]
        saved = nothing - int(costs.approve[rows].sum())
        for block in range(hold, top + 1, step):
            held = some < block
            reviewed = first_of_day(held, day, slots)
            each = np.where(
                ~held,
                costs.block[rows],
                np.where(reviewed, costs.review[rows], costs.unanswered[rows]),
            )
            cost = saved + int(each.sum())
            if cost < best[2]:
                best = (hold, block, cost, rate)
    return best


def draw_points(book: RuleBook, seed: int, trial: int) -> dict[str, int]:
    """Return the points of one trial. Trial 0 is what was written by hand."""
    if trial == 0:
        return {rule.name: rule.points for rule in book.rules}
    rng, step = np.random.default_rng([seed, trial]), book.point_step
    return {
        rule.name: int(rng.integers(rule.range[0] // step, rule.range[1] // step + 1)) * step
        for rule in book.rules
    }


def judge(
    book: RuleBook,
    payments: Payments,
    costs: Outcomes,
    slots: int,
    false_alarms: float,
    points: Mapping[str, int],
    number: int,
) -> Trial:
    """Find the best cut-offs for these points."""
    scores = np.zeros(len(payments.day), dtype=np.int64)
    for place, name in enumerate(book.names):
        if points[name]:
            scores[payments.fits[:, place]] += points[name]
    hold, block, cost, rate = best_cut_offs(
        scores, payments, costs, slots, book.point_step, false_alarms
    )
    return Trial(number, TunedRules(points=dict(points), hold=hold, block=block), cost, rate)


def search(
    book: RuleBook,
    payments: Payments,
    economics: Economics,
    false_alarms: float,
    trials: int,
    seed: int,
) -> list[Trial]:
    """Try random points. Trial 0 is what was written by hand."""
    costs, slots = Outcomes.of(payments, economics, book.last_resort), economics.reviews_per_day
    return [
        judge(book, payments, costs, slots, false_alarms, draw_points(book, seed, number), number)
        for number in range(trials)
    ]


def change_points(
    book: RuleBook, points: Mapping[str, int], movable: Sequence[str], rng: np.random.Generator
) -> dict[str, int]:
    """Move one to three of these rules by one to three steps, inside their ranges."""
    ranges, step, changed = {r.name: r.range for r in book.rules}, book.point_step, dict(points)
    for name in rng.choice(movable, size=min(int(rng.integers(1, 4)), len(movable)), replace=False):
        low, high = ranges[str(name)]
        move = int(rng.integers(1, 4)) * step * (1 if rng.random() < 0.5 else -1)
        moved = min(max(points[str(name)] + move, low), high)
        if moved == points[str(name)]:  # it stood at the edge, so go the other way
            moved = min(max(points[str(name)] - move, low), high)
        changed[str(name)] = moved
    return changed


def climb(
    book: RuleBook,
    payments: Payments,
    economics: Economics,
    false_alarms: float,
    start: Mapping[str, int],
    movable: Sequence[str],
    trials: int,
    seed: int,
) -> list[Trial]:
    """Change a few points at a time, and go on from the cheapest set so far.

    Trial 0 is the start itself, and `trials` changes follow. No set is tried twice.
    """
    costs, slots = Outcomes.of(payments, economics, book.last_resort), economics.reviews_per_day
    rng = np.random.default_rng([seed, 1_000])
    found = [judge(book, payments, costs, slots, false_alarms, start, 0)]
    seen = {tuple(start[name] for name in book.names)}
    while len(found) <= trials:
        points = change_points(book, cheapest(found).rules.points, movable, rng)
        key = tuple(points[name] for name in book.names)
        if key not in seen:
            seen.add(key)
            found.append(judge(book, payments, costs, slots, false_alarms, points, len(found)))
    return found


def cheapest(trials: Sequence[Trial]) -> Trial:
    return min(trials, key=lambda trial: (trial.cost_paise, trial.number))
