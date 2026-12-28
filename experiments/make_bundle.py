"""Trains what the live engine serves, and writes it to models/live/ (`make bundle`).

It repeats the first training of the evaluation on one development world: at the start of day 61,
from the log of the tuned rules, with the LC method. The prices of D3 come from the same days as in
the evaluation. So the live engine starts as the D3 of that world did. Simulated payments only.
"""

import argparse
import shutil
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import numpy as np
import xgboost as xgb

from engine.decisions.tune import tune_policy
from engine.features.registry import load_registry
from engine.rules import TunedRules, load_rule_book
from engine.scoring.model import Model
from engine.serving import LIVE, MODEL, ServedPolicy, ServedRules, load_live, seal_live
from experiments.bank import fit, past_of
from experiments.compare import scored
from experiments.findings import read_json
from experiments.measure import average_precision
from experiments.pieces import Pieces
from experiments.showcase import commit
from experiments.train_dev import OUT, rules_jobs
from experiments.world_job import CONFIG, chosen_learning
from experiments.worlds import World, load_world_run
from learning.bundle import save_bundle
from learning.log import DAY
from learning.recipes import request_only
from learning.train import train
from sim.config import load_seeds, load_world


def later_precision(world: World, model: Model, from_ms: int) -> float:
    """Return the average precision on the days after the training, or 0 without any fraud."""
    rows = np.flatnonzero(world.log.time_ms >= from_ms)
    truth = scored(world, rows)
    if not truth.is_fraud.any():
        return 0.0
    values = world.log.values[rows][:, world.log.columns(model.features)]
    return average_precision(truth, model.probability(values))


def make_bundle(world: World, rules_days: int, folder: Path) -> str:
    """Write the bundle and return its hash. An old one is replaced only once the new one loads."""
    registry, how, log = load_registry(), chosen_learning(), world.log
    first_ms = rules_days * DAY
    main = fit(log, first_ms, how, registry)
    settings = tune_policy(
        "D3", past_of(log, main, first_ms, how, registry), how.economics, how.config
    )
    small = how.recipe.model_copy(update={"features": request_only(registry)})
    trained = train(log, small, first_ms, registry, how.settings, how.economics)
    backup = trained.finished(how.calibration)
    source: dict[str, Any] = {
        "world": f"development world {world.seed}, simulated",
        "trained_at_start_of_day": rules_days + 1,
        "policy": "D3",
        "method": how.recipe.method,
        "calibration": how.calibration,
        "recipe": how.recipe.params.model_dump(mode="json"),
        "backup_data_sha256": trained.data_sha256,
        "commit": commit(),
        "xgboost": xgb.__version__,
    }
    metrics = {
        "note": "average precision on the days after the training, in one simulated world",
        "main": later_precision(world, main, first_ms),
        "backup": later_precision(world, backup, first_ms),
    }
    new = folder.with_name(f"{folder.name}.unfinished")
    shutil.rmtree(new, ignore_errors=True)
    model_manifest = save_bundle(new / MODEL, main, backup, source, metrics, registry)
    tuned = TunedRules.model_validate(read_json(CONFIG / "chosen.json")["rules"])
    policy = ServedPolicy(settings=settings, reasons=how.settings.reasons.top)
    seal_live(new, model_manifest, policy, ServedRules(book=load_rule_book(), tuned=tuned))
    sha256 = load_live(new, registry).sha256
    shutil.rmtree(folder, ignore_errors=True)
    new.rename(folder)
    return sha256


def main(arguments: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--world", default="full")
    parser.add_argument("--out", type=Path, default=OUT, help="where finished runs are kept")
    parser.add_argument("--folder", type=Path, default=LIVE)
    options = parser.parse_args(arguments)
    config, seed, how = load_world(options.world), load_seeds().development[0], chosen_learning()
    tuned = TunedRules.model_validate(read_json(CONFIG / "chosen.json")["rules"])
    pieces, jobs = Pieces(options.out, how.settings.threads), rules_jobs(config, [seed], tuned)
    pieces.run("One development world under the tuned rules", jobs)
    world = load_world_run(pieces.folder(jobs[0].name), seed)
    sha256 = make_bundle(world, config.schedule.rules_days, options.folder)
    print(f"Wrote {options.folder.name}, {sha256}")


if __name__ == "__main__":
    main()
