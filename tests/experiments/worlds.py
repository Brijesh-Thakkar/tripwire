"""One small world for the tests of the models: 400 cards, under simple rules."""

from pathlib import Path

from engine.features.measures import Observation
from engine.features.registry import load_registry
from engine.rules import Rules, TunedRules, load_rule_book
from experiments.worlds import World, load_world_run, run_and_save
from sim.config import SimConfig
from sim.policy import Action
from tests.sim.worlds import small

REGISTRY = load_registry()


def small_config(days: int = 120) -> SimConfig:
    return small(cards=400, days=days, changes={"fraud": {"rate": 0.015}})


def hand_rules() -> Rules:
    book = load_rule_book()
    points = {rule.name: rule.points for rule in book.rules}
    return Rules(book, TunedRules(points=points, hold=35, block=60), REGISTRY)


def small_world(folder: Path, seed: int = 1, days: int = 120) -> World:
    rules = hand_rules()

    def decide(found: Observation) -> Action:
        return rules.decide(found.values)

    run_and_save(small_config(days), seed, REGISTRY, decide, "approve", folder)
    return load_world_run(folder, seed)
