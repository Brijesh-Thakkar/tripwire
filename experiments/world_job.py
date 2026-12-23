"""Everything that is measured in one world, with the choices of the development worlds.

The development runs and the final evaluation share it, so both do exactly the same.
"""

import resource
from pathlib import Path
from typing import Any

from engine.decisions.tune import load_policy_config
from engine.economics import Economics, load_economics
from engine.features.registry import load_registry
from engine.rules import Rules, TunedRules, load_rule_book
from experiments.bank import Learning
from experiments.exploration import explored_facts, explorer_of
from experiments.findings import read_json
from experiments.gate_models import judge_models
from experiments.measure import load_model_gates
from experiments.money import WorldRuns, all_policies, money, periods
from experiments.pieces import REPO
from experiments.train_dev import METHOD, SIM_FILES, kept_params, recipes_of
from learning.recipes import Recipe, every_feature
from learning.settings import load_settings
from sim import economics as simulator
from sim.config import SimConfig

CONFIG = REPO / "config"
MEGABYTES = 2_000
MONEY_CODE = (
    "bank",
    "exploration",
    "gate_models",
    "measure",
    "money",
    "quick",
    "redteam",
    "world_job",
)
# Everything that a money run depends on, besides the simulator.
MONEY_FILES = [
    *SIM_FILES,
    *(CONFIG / name for name in ("chosen.json", "gates.toml", "learning.toml", "policy.toml")),
    CONFIG / "rules.yaml",
    REPO / "engine" / "rules.py",
    *(REPO / "engine" / "scoring").glob("*.py"),
    *(REPO / "engine" / "decisions").glob("*.py"),
    *(REPO / "learning").glob("*.py"),
    *(REPO / "experiments" / f"{name}.py" for name in MONEY_CODE),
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


def start_world(
    config: SimConfig, seed: int, folder: Path, economics: Economics | None = None
) -> WorldRuns:
    how = chosen_learning(economics)
    prices = simulator_prices(how.economics)
    return WorldRuns(config, seed, load_registry(), chosen_rules(), how, prices, folder)


def whole_world(runs: WorldRuns, seed: int, name: str) -> dict[str, Any]:
    """Run every policy, judge the models of gate G3, and run D3 once more with exploration."""
    edges = load_model_gates().band_edges_paise
    m3 = runs.reference_models()
    recipes = recipes_of(kept_params(), runs.registry)
    found = all_policies(runs, name, edges, m3)
    done = runs.policy("D3", explorer=explorer_of(runs, seed))
    return found | {
        "models": judge_models(
            runs, chosen_rules(), m3, {one: recipes[one] for one in ("M1", "M2")}, edges
        ),
        "exploration": explored_facts(runs, done)
        | {"money": money(done.score), "periods": periods(done, runs.d0, m3, edges)},
        "peak_megabytes": peak_megabytes(),
    }
