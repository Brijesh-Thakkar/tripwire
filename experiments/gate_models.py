"""Scores M0, M1, M2 and M3 on the payments of the D0 run, for gate G3.

It gives the same numbers as `make train-dev`, but from a run in memory, so that a test world leaves
no log on the disk. A development run compares both.
"""

from collections.abc import Mapping, Sequence
from typing import Any

import numpy as np

from engine.rules import Rules
from engine.scoring.calibration import Floats
from engine.scoring.model import Model
from experiments.measure import average_precision, losses_by_band
from experiments.money import WorldRuns, known_by, truth_rows
from learning.recipes import Recipe
from learning.train import train


def judge_models(
    runs: WorldRuns,
    rules: Rules,
    m3: Sequence[tuple[int, Model]],
    others: Mapping[str, Recipe],
    edges: Sequence[int],
) -> dict[str, Any]:
    """Return the average precision of each, and the predicted and actual loss of the models.

    `m3` holds the models that `runs.reference_models` trained, so they are not trained twice.
    """
    bank = runs.d0.bank
    assert bank is not None  # noqa: S101 - D0 always has one
    records, how = bank.records, runs.how
    starts = [at for at, _ in m3]
    places = np.searchsorted(records.time_ms[: records.count], starts).tolist()
    spans = list(zip(places, [*places[1:], records.count], strict=True))
    values = records.values
    payments = truth_rows(records, runs.d0.fraud_kind, places[0], records.count)
    scores: dict[str, list[Floats]] = {name: [] for name in ("M3", *others)}
    for (at, model), (start, stop) in zip(m3, spans, strict=True):
        scores["M3"].append(model.probability(values[start:stop]))
        log = records.log(runs.registry.names, known_by(runs.d0.labels, at))
        for name, recipe in others.items():
            trained = train(log, recipe, at, runs.registry, how.settings, how.economics)
            raw = trained.raw(log, start, stop)
            scores[name].append(trained.calibrations[how.calibration].apply(raw))
    points = rules.scores(values[places[0] : records.count]).astype(np.float64)
    found: dict[str, Any] = {"M0": {"average_precision": average_precision(payments, points)}}
    for name, parts in scores.items():
        p = np.concatenate(parts)
        found[name] = {
            "average_precision": average_precision(payments, p),
            "bands": losses_by_band(payments, p, edges),
        }
    return found
