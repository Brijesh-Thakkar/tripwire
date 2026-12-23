"""What exploration costs, what it says about the blocks, and what it teaches the model (EXP-4, 5).

A would-be block that went through with chance e stands for 1 / e of them. So the bank can estimate
how many of its blocks were right, only from the few that it let through. The estimate covers only
what exploration covers: amounts up to the limit, before the day's budget was used up.
"""

import hashlib
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

import numpy as np

from engine.decisions.explore import Explorer, load_explore_config
from engine.decisions.tune import daily_fraud_loss
from experiments.bank import Learning
from experiments.measure import Interval
from experiments.money import Finished, WorldRuns, known_by
from learning.calibrate import targets
from learning.delay import estimate_delay
from learning.training_set import reported_fraud
from sim.clock import DAY

RESAMPLES = 2_000


def simulation_key(seed: int) -> bytes:
    """Return the key of the draws in one simulated world, so that a run can be repeated.

    A bank that serves real requests must use a secret instead. This one protects nothing.
    """
    return hashlib.sha256(f"tripwire simulated exploration {seed}".encode()).digest()


def explorer_of(runs: WorldRuns, seed: int) -> Explorer:
    how: Learning = runs.how
    loss = daily_fraud_loss(runs.past, how.economics)
    return Explorer(load_explore_config(), simulation_key(seed), loss)


def explored_facts(runs: WorldRuns, done: Finished) -> dict[str, Any]:
    """Return what the bank could know on the last day, and the truth beside it."""
    bank = done.bank
    assert bank is not None  # noqa: S101 - only a policy explores
    end = runs.config.world.days * DAY
    log = bank.records.log(runs.registry.names, known_by(done.labels, end))
    rows = np.array(sorted(bank.explored), dtype=np.int64)
    fraud = targets(
        reported_fraud(log, end)[rows], end - log.time_ms[rows], estimate_delay(log, end)
    )
    through = log.approved[rows]
    weight = np.where(through, 1 / bank.records.chance[rows], 0.0)
    names = [one.decode() for one in log.ids[rows].tolist()]
    is_fraud = np.array([name in done.fraud_kind for name in names], dtype=np.bool_)
    cards: dict[str, list[float]] = {}
    for row, w, y in zip(rows.tolist(), weight.tolist(), fraud.tolist(), strict=True):
        one = cards.setdefault(bank.explored[row], [0.0, 0.0])
        one[0] += w * y
        one[1] += w
    late = log.time_ms[: bank.records.count] >= runs.first_ms
    refused = int(np.count_nonzero(late & ~log.approved))
    return {
        "covered": len(rows),
        "covered_frauds": int(is_fraud.sum()),
        "let_through": int(through.sum()),
        "let_through_frauds": int((through & is_fraud).sum()),
        "refused": refused,
        "by_card": sorted(one for one in cards.values() if one[1]),
        "cards_without": sum(not one[1] for one in cards.values()),
    }


@dataclass(frozen=True)
class Estimate:
    precision: Interval  # what the bank would say
    truth: float

    @property
    def error(self) -> float:
        return self.precision.mean - self.truth


def block_precision(worlds: Sequence[Mapping[str, Any]], confidence: float) -> Estimate | None:
    """Pool the worlds. The interval draws whole cards again and again, inside each world.

    Without a single payment that went through there is no estimate.
    """
    if not any(world["by_card"] for world in worlds):
        return None
    rng = np.random.default_rng(6)
    sums, drawn = np.zeros(2), np.zeros((RESAMPLES, 2))
    for world in worlds:
        cards = np.array(world["by_card"], dtype=np.float64).reshape(-1, 2)
        sums += cards.sum(axis=0)
        # Cards of which nothing went through can be drawn too. They add nothing.
        count = len(cards) + world["cards_without"]
        if len(cards):
            for number in range(RESAMPLES):
                picks = rng.integers(0, count, count)
                drawn[number] += cards[picks[picks < len(cards)]].sum(axis=0)
    truth = sum(w["covered_frauds"] for w in worlds) / sum(w["covered"] for w in worlds)
    kept = drawn[drawn[:, 1] > 0]
    tail = (1 - confidence) / 2
    low, high = np.quantile(kept[:, 0] / kept[:, 1], [tail, 1 - tail]).tolist()
    return Estimate(Interval(float(sums[0] / sums[1]), low, high), truth)
