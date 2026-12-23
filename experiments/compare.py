"""Trains models on the schedule of SIM-8 and scores the payments that follow each training.

Every model is trained and judged on the same run, in which the rules (D0) decided for the whole
time. A model never decides here, so all of them face the same payments.
"""

import dataclasses
import json
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
from numpy.typing import NDArray

from engine.features.registry import load_registry
from engine.scoring.calibration import Floats
from experiments.measure import Scored, average_precision
from experiments.rewire import link_names
from experiments.worlds import World, load_world_run
from learning.log import DAY, Log
from learning.recipes import Params, Recipe, every_feature
from learning.settings import CalibrationKind, load_settings
from learning.train import Trained, train
from sim.config import Schedule


@dataclass(frozen=True)
class Round:
    """One training, and the payments that it scores until the next one."""

    cut_off_ms: int
    start: int
    stop: int


def rounds(log: Log, schedule: Schedule, days: int) -> list[Round]:
    first, every = schedule.rules_days, schedule.retrain_every_days
    starts = list(range(first, days, every))
    edges = np.searchsorted(log.time_ms, [day * DAY for day in [*starts, days]]).tolist()
    return [
        Round(day * DAY, start, stop)
        for day, start, stop in zip(starts, edges[:-1], edges[1:], strict=True)
    ]


def scored(world: World, rows: NDArray[np.int64]) -> Scored:
    log = world.log
    return Scored(
        kind=world.truth.kind[rows],
        amount_paise=log.amount_paise[rows],
        time_ms=log.time_ms[rows],
        card=world.truth.card[rows],
        approved=log.approved[rows],
    )


def with_links(world: World, links: Path) -> World:
    """Return the world with rewired link features in the place of the real ones."""
    names = link_names(load_registry())
    values = np.array(world.log.values)
    values[:, world.log.columns(names)] = np.load(links)
    return dataclasses.replace(world, log=dataclasses.replace(world.log, values=values))


def describe(trained: Trained) -> dict[str, Any]:
    return {
        "cut_off_day": trained.cut_off_ms // DAY,
        "sets": [
            {
                "source": one.source,
                "payments": len(one.row),
                "frauds": int(one.is_fraud.sum()),
                "sample_rate": one.sample_rate,
                "sha256": one.sha256,
            }
            for one in trained.sets
        ],
        "calibrations": {
            kind: one.model_dump(mode="json")
            for kind, one in trained.calibrations.items()
            if kind != "isotonic"  # hundreds of numbers
        },
    }


def score_world(
    folder: Path,
    seed: int,
    recipe: Recipe,
    schedule: Schedule,
    days: int,
    links: Path | None,
    out: Path,
) -> None:
    """Save the raw score and each calibrated probability of every payment on the scoring days."""
    registry, settings = load_registry(), load_settings()
    world = load_world_run(folder, seed)
    if links is not None:
        world = with_links(world, links)
    raw: list[Floats] = []
    calibrated: dict[CalibrationKind, list[Floats]] = {
        kind: [] for kind in settings.calibration.methods
    }
    story = []
    for one in rounds(world.log, schedule, days):
        trained = train(world.log, recipe, one.cut_off_ms, registry, settings)
        raw.append(trained.raw(world.log, one.start, one.stop))
        for kind, values in calibrated.items():
            values.append(trained.calibrations[kind].apply(raw[-1]))
        story.append(describe(trained))
    joined = {kind: np.concatenate(values) for kind, values in calibrated.items()}
    np.savez(out / "scores.npz", raw=np.concatenate(raw), **joined)  # type: ignore[arg-type]
    (out / "story.json").write_text(json.dumps(story, indent=1), encoding="utf-8")


def search_world(
    folder: Path,
    seed: int,
    features: Sequence[str],
    trials: Sequence[Params],
    schedule: Schedule,
    days: int,
    out: Path,
) -> None:
    """Save the average precision of every trial, on the rounds that the settings name."""
    registry, settings = load_registry(), load_settings()
    world = load_world_run(folder, seed)
    every = rounds(world.log, schedule, days)
    judged = [every[number] for number in settings.search.rounds]
    rows = np.concatenate([np.arange(one.start, one.stop) for one in judged])
    payments, found = scored(world, rows), []
    for params in trials:
        recipe = Recipe(features=tuple(features), method="L2", params=params)
        scores = []
        for one in judged:
            trained = train(world.log, recipe, one.cut_off_ms, registry, settings)
            # Platt keeps the order of the scores, and makes the rounds comparable.
            raw = trained.raw(world.log, one.start, one.stop)
            scores.append(trained.calibrations["platt"].apply(raw))
        found.append(average_precision(payments, np.concatenate(scores)))
    (out / "trials.json").write_text(json.dumps(found), encoding="utf-8")


def all_but(names: Sequence[str]) -> tuple[str, ...]:
    everything = every_feature(load_registry())
    if not set(names) <= set(everything):
        raise ValueError("unknown feature")
    return tuple(name for name in everything if name not in names)
