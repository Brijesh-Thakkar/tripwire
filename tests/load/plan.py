"""Reads config/load.toml, and says which payments each stage sends."""

import tomllib
from typing import NamedTuple

from tests.commands import REPO

PAUSE = 5  # seconds between two stages


class Stage(NamedTuple):
    name: str
    rate: int  # payments a second
    seconds: int
    start: int  # seconds after the beginning
    first: int  # the number of its first payment
    p99_ms: int | None  # the target. A step has none

    @property
    def planned(self) -> int:
        return self.rate * self.seconds


class Limits(NamedTuple):
    memory_bytes: int
    late_share: float
    late_ms: int


class World(NamedTuple):
    seed: int
    days: int
    payments: int


class Plan(NamedTuple):
    world: World
    limits: Limits
    stages: list[Stage]


def load_plan(profile: str) -> Plan:
    config = tomllib.loads((REPO / "config/load.toml").read_text(encoding="utf-8"))
    chosen = config[profile]
    wanted: list[tuple[str, int, int, int | None]] = [
        (f"fixed_{one['rate']}", one["rate"], one["seconds"], one["p99_ms"])
        for one in chosen["fixed"]
    ]
    if steps := chosen.get("steps"):
        rates = range(steps["first"], steps["last"] + 1, steps["by"])
        wanted += [(f"step_{rate}", rate, steps["seconds"], None) for rate in rates]
    stages: list[Stage] = []
    start = first = 0
    for name, rate, seconds, target in wanted:
        stages.append(Stage(name, rate, seconds, start, first, target))
        start += seconds + PAUSE
        first += rate * seconds + rate  # k6 may start one more than planned
    return Plan(World(**config["world"]), Limits(**config["limits"]), stages)
