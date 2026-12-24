"""What exploration costs, what it says about the blocks, and what it teaches the model (EXP-4, 5).

A would-be block that went through with chance e stands for 1 / e of them. So the bank can estimate
how many of its blocks were right, only from the few that it let through. The estimate covers only
what exploration covers: amounts up to the limit, before the day's budget was used up, and the first
would-be block of each card and day. After a refused one the later ones cannot go through, so
nothing can be said about them.
"""

import hashlib
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

import numpy as np
from numpy.typing import NDArray

from engine.decisions.explore import Explorer, load_explore_config
from engine.decisions.tune import daily_fraud_loss
from experiments.bank import Learning
from experiments.measure import Interval
from experiments.money import Finished, WorldRuns, known_by
from learning.calibrate import targets
from learning.delay import estimate_delay
from learning.log import Bools, Floats, Ints
from learning.training_set import reported_fraud
from sim.clock import DAY

RESAMPLES = 2_000
MAIN = "robust"  # the estimate that gate G4 looks at. Chosen on development world 1001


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
    """Return what the bank could know on the last day, and the truth beside it.

    `blocks` has one entry for each would-be block that exploration covers. No name of a payment or
    card leaves this function: cards become numbers.
    """
    bank = done.bank
    assert bank is not None  # noqa: S101 - only a policy explores
    end = runs.config.world.days * DAY
    log = bank.records.log(runs.registry.names, known_by(done.labels, end))
    rows = np.array([row for row, (_, first) in bank.explored.items() if first], dtype=np.int64)
    later = [row for row, (_, first) in bank.explored.items() if not first]
    cards = {row: card for row, (card, _) in bank.explored.items()}
    # A late report must not turn a fraud into a genuine payment. So each report that has arrived
    # stands for those that are still to come, as in the calibration.
    delay = estimate_delay(log, end)
    age = end - log.time_ms[rows]
    reported = reported_fraud(log, end)[rows]
    names = [one.decode() for one in log.ids[rows].tolist()]
    numbers = {card: n for n, card in enumerate(sorted(set(cards.values())))}
    late = log.time_ms >= runs.first_ms
    return {
        "refused": int(np.count_nonzero(late & ~log.approved)),
        "later": len(later),
        "later_frauds": sum(log.ids[row].decode() in done.fraud_kind for row in later),
        "report_share_by_day": delay.by_day.tolist(),
        "blocks": {
            "card": [numbers[cards[row]] for row in rows.tolist()],
            "time_ms": log.time_ms[rows].tolist(),
            "amount_paise": log.amount_paise[rows].tolist(),
            "p": bank.records.p[rows].tolist(),
            "chance": bank.records.chance[rows].tolist(),
            "through": log.approved[rows].tolist(),
            "frauds": targets(reported, age, delay).tolist(),  # known to the bank only if through
            "is_fraud": [name in done.fraud_kind for name in names],
        },
    }


@dataclass(frozen=True)
class Blocks:
    """The would-be blocks of several worlds that exploration covers."""

    card: Ints  # no two worlds share a number
    p: Floats
    chance: Floats
    through: Bools
    frauds: Floats  # how many frauds each stands for, as far as the bank can tell. 0 if refused
    is_fraud: Bools  # the truth


def blocks_of(worlds: Sequence[Mapping[str, Any]]) -> Blocks:
    parts = [world["blocks"] for world in worlds]
    card = [number * 10**6 + np.array(one["card"], np.int64) for number, one in enumerate(parts)]

    def join(name: str, kind: Any) -> NDArray[Any]:
        return np.concatenate([np.array(one[name], dtype=kind) for one in parts])

    through = join("through", np.bool_)
    return Blocks(
        card=np.concatenate(card),
        p=join("p", np.float64),
        chance=join("chance", np.float64),
        through=through,
        frauds=np.where(through, join("frauds", np.float64), 0.0),
        is_fraud=join("is_fraud", np.bool_),
    )


def _weighted(sums: Floats) -> Floats:
    """The plain weighted estimate: the weighted frauds by the weighted payments."""
    result: Floats = sums[..., 0] / sums[..., 1]
    return result


def _robust(sums: Floats) -> Floats:
    """The mean p of all covered blocks, corrected by the weighted errors of p where it is known."""
    result: Floats = sums[..., 3] / sums[..., 4] + sums[..., 2] / sums[..., 4]
    return result


ESTIMATES = {"weighted": _weighted, "robust": _robust}


def _columns(blocks: Blocks) -> list[Floats]:
    w = np.where(blocks.through, 1 / blocks.chance, 0.0)
    return [w * blocks.frauds, w, w * (blocks.frauds - blocks.p), blocks.p, np.ones(len(w))]


def sums_of(blocks: Blocks) -> Floats:
    """Return all that an estimate needs. Sums of several worlds can be added."""
    return np.array([one.sum() for one in _columns(blocks)])


def estimate_of(blocks: Blocks, method: str) -> float:
    return float(ESTIMATES[method](sums_of(blocks)))


@dataclass(frozen=True)
class Estimate:
    precision: Interval  # what the bank would say
    truth: float

    @property
    def error(self) -> float:
        return self.precision.mean - self.truth


def block_precision(blocks: Blocks, confidence: float, method: str = MAIN) -> Estimate | None:
    """Estimate which share of the covered blocks was right. The interval draws whole cards.

    Without a single payment that went through there is no estimate.
    """
    if not blocks.through.any():
        return None
    columns = _columns(blocks)
    _, place = np.unique(blocks.card, return_inverse=True)
    cards = np.column_stack([np.bincount(place, weights=one) for one in columns])
    rng, estimate = np.random.default_rng(6), ESTIMATES[method]
    drawn = np.empty((RESAMPLES, cards.shape[1]))
    for number in range(RESAMPLES):
        drawn[number] = (
            np.bincount(rng.integers(0, len(cards), len(cards)), minlength=len(cards)) @ cards
        )
    kept = drawn[drawn[:, 1] > 0]
    tail = (1 - confidence) / 2
    low, high = np.quantile(estimate(kept), [tail, 1 - tail]).tolist()
    return Estimate(Interval(estimate_of(blocks, method), low, high), float(blocks.is_fraud.mean()))
