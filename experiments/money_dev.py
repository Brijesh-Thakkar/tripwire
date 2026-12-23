"""Runs every policy on the development worlds, in the closed loop (`make money-dev`).

Finished worlds stay in out/money-dev/, so a stopped run continues.
"""

import argparse
import json
import resource
from collections.abc import Sequence
from functools import partial
from pathlib import Path

from engine.decisions.tune import load_policy_config
from engine.economics import Economics, load_economics
from engine.features.registry import load_registry
from engine.rules import Rules, TunedRules, load_rule_book
from experiments.bank import Learning
from experiments.findings import read_json
from experiments.measure import load_model_gates
from experiments.money import WorldRuns, all_policies
from experiments.money_results import write_money_results
from experiments.pieces import REPO, Job, Pieces, key_of
from experiments.train_dev import METHOD, SIM_FILES, kept_params, write_json
from learning.recipes import Recipe, every_feature
from learning.settings import load_settings
from sim import economics as simulator
from sim.config import SimConfig, load_seeds, load_world

OUT, CONFIG = REPO / "out" / "money-dev", REPO / "config"
MEGABYTES = 2_000
# Everything that a money run depends on, besides the simulator.
MONEY_FILES = [
    *SIM_FILES,
    *(CONFIG / name for name in ("chosen.json", "gates.toml", "learning.toml", "policy.toml")),
    CONFIG / "rules.yaml",
    REPO / "engine" / "rules.py",
    *(REPO / "engine" / "scoring").glob("*.py"),
    *(REPO / "engine" / "decisions").glob("*.py"),
    *(REPO / "learning").glob("*.py"),
    *(REPO / "experiments" / f"{name}.py" for name in ("bank", "money", "quick", "measure")),
]


def chosen_learning(economics: Economics | None = None) -> Learning:
    """Return how M3 learns: with the settings that the development worlds chose."""
    chosen, registry = read_json(CONFIG / "chosen.json"), load_registry()
    recipe = Recipe(features=every_feature(registry), method=METHOD, params=kept_params()["M3"])
    return Learning(
        recipe=recipe,
        calibration=chosen["calibration"],
        settings=load_settings(),
        config=load_policy_config(),
        economics=economics or load_economics(),
    )


def chosen_rules() -> Rules:
    tuned = TunedRules.model_validate(read_json(CONFIG / "chosen.json")["rules"])
    return Rules(load_rule_book(), tuned, load_registry())


def simulator_prices(economics: Economics) -> simulator.Economics:
    """Give the scorer the same prices as the engine."""
    return simulator.Economics.model_validate(economics.model_dump())


def peak_megabytes() -> int:
    return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss // 1_000


def money_world(config: SimConfig, seed: int, name: str, out: Path) -> None:
    """Run all policies in one world and save what the tables need."""
    how = chosen_learning()
    prices = simulator_prices(how.economics)
    runs = WorldRuns(config, seed, load_registry(), chosen_rules(), how, prices, out)
    found = all_policies(runs, name, load_model_gates().band_edges_paise)
    write_json(out / "world.json", found | {"peak_megabytes": peak_megabytes()})


def money_jobs(config: SimConfig, seeds: Sequence[int]) -> list[Job]:
    key = key_of("money", config.model_dump(), files=MONEY_FILES)
    return [
        Job(
            name=f"money-{seed}",
            key=key_of(key, seed),
            work=partial(money_world, config, seed, str(seed)),
            megabytes=MEGABYTES,
        )
        for seed in seeds
    ]


def main(arguments: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--world", default="full")
    parser.add_argument("--out", type=Path, default=OUT)
    parser.add_argument("--results", type=Path, default=REPO / "docs" / "money-dev.md")
    options = parser.parse_args(arguments)
    pieces = Pieces(options.out, threads=load_settings().threads)
    jobs = money_jobs(load_world(options.world), load_seeds().development)
    pieces.run("Every policy in every world", jobs)
    worlds = [read_json(pieces.folder(job.name) / "world.json") for job in jobs]
    text = write_money_results({"worlds": worlds}, load_model_gates().confidence)
    options.results.write_text(text, encoding="utf-8")
    print(json.dumps({"wrote": options.results.name}))


if __name__ == "__main__":
    main()
