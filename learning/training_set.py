"""Training sets: a cut-off time T, and only what the bank knew at T (LAB-2).

Two kinds exist, and they are never mixed (LAB-3). "reports" are customers' fraud reports on
approved payments. "verdicts" are analysts' answers on the few payments that looked risky enough
to be held. Each set says which kind it is, and a model learns from one kind only.

A payment that was blocked has no outcome, so it is in neither, unless an analyst refused it.
"""

import hashlib
import json
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

import numpy as np

from learning.log import DAY, Bools, Floats, Ints, Log

Source = Literal["reports", "verdicts"]
Rule = Literal["L0", "L1"]
ID_WORDS = 3  # an ID of up to 24 characters


@dataclass(frozen=True)
class TrainingSet:
    source: Source
    cut_off_ms: int
    row: Ints  # places in the log, in order of time
    is_fraud: Bools  # as known at the cut-off, not the truth
    sample_rate: float  # the share of genuine payments that was kept
    sha256: str  # of the definition and of all its content
    weight: Floats | None = None  # None: every payment counts once


def reported_fraud(log: Log, cut_off_ms: int) -> Bools:
    """Say for each payment whether the newest customer report that had arrived calls it fraud."""
    labels = log.labels
    known = (labels.known_ms <= cut_off_ms) & ~labels.by_analyst
    result = np.zeros(len(log.ids), dtype=np.bool_)
    result[labels.row[known]] = labels.is_fraud[known]  # the last one counts, if there are more
    return result


def draws(ids: np.ndarray[tuple[int], np.dtype[np.bytes_]], seed: int) -> Floats:
    """Return a fixed number from 0 to 1 for each payment, whatever else is in the set.

    So a payment that is in the sample today is still in it at the next training.
    """
    words = ids.astype(f"S{8 * ID_WORDS}").view("<u8").reshape(-1, ID_WORDS)
    mixed = np.full(len(ids), seed, dtype=np.uint64)
    for word in range(ID_WORDS):  # splitmix64, https://prng.di.unimi.it/splitmix64.c
        mixed = (mixed ^ words[:, word]) + np.uint64(0x9E3779B97F4A7C15)
        mixed = (mixed ^ (mixed >> np.uint64(30))) * np.uint64(0xBF58476D1CE4E5B9)
        mixed = (mixed ^ (mixed >> np.uint64(27))) * np.uint64(0x94D049BB133111EB)
        mixed ^= mixed >> np.uint64(31)
    result: Floats = (mixed >> np.uint64(11)).astype(np.float64) / 2**53
    return result


def reports_set(
    log: Log,
    features: Sequence[str],
    cut_off_ms: int,
    until_ms: int,
    rule: Rule,
    mature_days: int,
    sample_rate: float,
    seed: int,
) -> TrainingSet:
    """Return the approved payments made before `until_ms`, with what was reported by the cut-off.

    L0 calls every payment without a report genuine. L1 does so only once it is old enough, and
    keeps all reported fraud. Every fraud stays, and genuine payments are sampled (ML-1).
    """
    fraud = reported_fraud(log, cut_off_ms)
    usable = log.approved & (log.settled_ms <= cut_off_ms) & (log.time_ms < until_ms)
    genuine = usable & ~fraud
    if rule == "L1":
        genuine &= log.time_ms <= cut_off_ms - mature_days * DAY
    kept = (usable & fraud) | (genuine & (draws(log.ids, seed) < sample_rate))
    how: dict[str, str | int] = {"rule": rule, "mature_days": mature_days, "seed": seed}
    return _finish(log, features, "reports", cut_off_ms, until_ms, kept, fraud, sample_rate, how)


def verdicts_set(log: Log, features: Sequence[str], cut_off_ms: int, until_ms: int) -> TrainingSet:
    """Return the payments made before `until_ms` that an analyst had judged by the cut-off."""
    labels = log.labels
    known = (labels.known_ms <= cut_off_ms) & labels.by_analyst
    kept = np.zeros(len(log.ids), dtype=np.bool_)
    fraud = kept.copy()
    kept[labels.row[known]] = True
    fraud[labels.row[known]] = labels.is_fraud[known]
    kept &= log.time_ms < until_ms
    return _finish(log, features, "verdicts", cut_off_ms, until_ms, kept, fraud, 1.0, {})


def _finish(
    log: Log,
    features: Sequence[str],
    source: Source,
    cut_off_ms: int,
    until_ms: int,
    kept: Bools,
    fraud: Bools,
    sample_rate: float,
    rule: dict[str, str | int],
) -> TrainingSet:
    if until_ms > cut_off_ms:
        raise ValueError("a payment cannot be learned from before it happened")
    row = np.flatnonzero(kept)
    definition = rule | {
        "source": source,
        "cut_off_ms": cut_off_ms,
        "until_ms": until_ms,
        "sample_rate": sample_rate,
        "features": list(features),
    }
    digest = hashlib.sha256(json.dumps(definition, sort_keys=True).encode())
    for part in (log.ids[row], fraud[row], log.values[row][:, log.columns(features)]):
        digest.update(np.ascontiguousarray(part).tobytes())
    weight = log.weights(row)
    if weight is not None:
        digest.update(weight.tobytes())
    return TrainingSet(source, cut_off_ms, row, fraud[row], sample_rate, digest.hexdigest(), weight)
