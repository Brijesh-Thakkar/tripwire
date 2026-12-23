"""Runs every policy on the development worlds, in the closed loop (`make money-dev`).

Four kinds of job: every policy and exploration, the red team in one world, other prices, and other
numbers of review slots (DEC-6). Finished jobs stay in out/money-dev/, so a stopped run continues.
"""

import argparse
from collections.abc import Callable, Mapping, Sequence
from functools import partial
from pathlib import Path
from typing import Any

from engine.economics import load_economics
from experiments.findings import read_json
from experiments.measure import load_model_gates
from experiments.money import Finished, money
from experiments.money_results import write_money_results
from experiments.money_tables import rescored
from experiments.pieces import FEW_POLICIES_MEGABYTES, REPO, WORLD_MEGABYTES, Job, Pieces, key_of
from experiments.redteam import attack, without_defence
from experiments.train_dev import write_json
from experiments.world_job import (
    MONEY_FILES,
    chosen_learning,
    peak_megabytes,
    simulator_prices,
    start_world,
    whole_world,
)
from learning.settings import load_settings
from sim import economics as simulator
from sim.config import SimConfig, load_seeds, load_world

OUT = REPO / "out" / "money-dev"
SENSITIVE_WORLDS = 3  # the first of the development worlds, to stay under 45 minutes
# DEC-6. One value changes at a time, to both ends of its range. The main runs have the default.
# Left out to save time: a loss share of 0.75, an annoyance of 500 rupees, and 10 slots.
PRICES: tuple[tuple[str, float], ...] = (
    ("loss_share", 0.5),
    ("annoyance_paise", 5_000),
    ("annoyance_paise", 100_000),
    ("lost_income_share", 0.01),
    ("lost_income_share", 0.05),
)
SLOTS = (0, 100)


def money_world(config: SimConfig, seed: int, out: Path) -> None:
    write_json(out / "world.json", whole_world(start_world(config, seed, out), seed, str(seed)))


def red_world(config: SimConfig, seed: int, out: Path) -> None:
    runs = start_world(config, seed, out)
    settings = runs.settings("D3")
    parts = {"on": settings, "off": without_defence(settings)}
    found = {name: attack(runs, one) for name, one in parts.items()}
    write_json(out / "red.json", found | {"world": str(seed)})


def short(done: Finished) -> dict[str, Any]:
    return briefly(money(done.score))


def briefly(found: Mapping[str, Any]) -> dict[str, Any]:
    kept = ("cost_paise", "false_alarm_rate", "fraud_value_stopped", "reviews")
    return {name: found[name] for name in kept}


def price_world(
    config: SimConfig, seed: int, points: Sequence[tuple[str, float]], out: Path
) -> None:
    """Run D1 and D3 at other prices. D0 does not look at prices, so its run is priced again."""
    runs, rows = start_world(config, seed, out), []
    d0, usual = money(runs.d0.score), runs.economics
    known: dict[tuple[float | None, str], tuple[dict[str, Any], simulator.Economics]] = {}
    for name, value in points:
        economics = load_economics().model_copy(update={name: value})
        prices = simulator_prices(economics)
        here = runs.at_prices(chosen_learning(economics), prices)
        row = {"D3": short(here.policy("D3"))}
        # D1 looks at prices only to set its cut-off. With the same one, it is the same run.
        settings = here.settings("D1")
        same = settings.cut_off, settings.caution.model_dump_json()
        if same not in known:
            known[same] = money(here.policy("D1", settings).score), prices
        d1, then = known[same]
        row["D1"] = briefly(d1) | {"cost_paise": rescored(d1, then, prices)}
        row["D0"] = briefly(d0) | {"cost_paise": rescored(d0, usual, prices)}
        rows.append({"name": name, "value": value, "policies": row})
    write_json(out / "rows.json", {"rows": rows, "peak_megabytes": peak_megabytes()})


def slot_world(config: SimConfig, seed: int, slots: int, out: Path) -> None:
    """Run D0, D1 and D3 with another number of review slots, from day 1 on."""
    economics = load_economics().model_copy(update={"reviews_per_day": slots})
    runs = start_world(config, seed, out, economics)
    row = {"D0": short(runs.d0)} | {kind: short(runs.policy(kind)) for kind in ("D1", "D3")}
    rows = [{"name": "reviews_per_day", "value": slots, "policies": row}]
    write_json(out / "rows.json", {"rows": rows, "peak_megabytes": peak_megabytes()})


def job(
    name: str,
    config: SimConfig,
    seed: int,
    work: Callable[[Path], None],
    *more: object,
    megabytes: int = FEW_POLICIES_MEGABYTES,
) -> Job:
    key = key_of("money", config.model_dump(), seed, more, files=MONEY_FILES)
    return Job(name=name, key=key, work=work, megabytes=megabytes)


def money_jobs(config: SimConfig, seeds: Sequence[int]) -> list[Job]:
    return [
        job(f"money-{s}", config, s, partial(money_world, config, s), megabytes=WORLD_MEGABYTES)
        for s in seeds
    ]


def red_job(config: SimConfig, seed: int) -> Job:
    return job(f"red-{seed}", config, seed, partial(red_world, config, seed))


def sensitivity_jobs(config: SimConfig, seeds: Sequence[int]) -> list[Job]:
    jobs = []
    for s in seeds:
        jobs.append(job(f"prices-{s}", config, s, partial(price_world, config, s, PRICES), PRICES))
        for slots in SLOTS:
            work = partial(slot_world, config, s, slots)
            jobs.append(job(f"slots-{slots}-{s}", config, s, work, slots))
    return jobs


def sensitivity_rows(
    pieces: Pieces, jobs: Sequence[Job], seeds: Sequence[int]
) -> list[dict[str, Any]]:
    """Put the worlds of each point together."""
    points: dict[tuple[str, float], list[dict[str, Any]]] = {}
    for one in jobs:
        for row in read_json(pieces.folder(one.name) / "rows.json")["rows"]:
            points.setdefault((row["name"], row["value"]), []).append(row["policies"])
    if any(len(worlds) != len(seeds) for worlds in points.values()):
        raise ValueError("a point is missing in one of the worlds")
    return [{"name": name, "value": value, "worlds": w} for (name, value), w in points.items()]


def main(arguments: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--world", default="full")
    parser.add_argument("--out", type=Path, default=OUT)
    parser.add_argument("--results", type=Path, default=REPO / "docs" / "money-dev.md")
    parser.add_argument("--only-policies", action="store_true", help="leave the sensitivity out")
    options = parser.parse_args(arguments)
    config, seeds = load_world(options.world), load_seeds().development
    pieces = Pieces(options.out, threads=load_settings().threads)
    jobs = money_jobs(config, seeds)
    pieces.run("Every policy in every world", jobs)
    found: dict[str, Any] = {
        "worlds": [read_json(pieces.folder(one.name) / "world.json") for one in jobs]
    }
    if not options.only_policies:
        red = red_job(config, seeds[0])
        pieces.run("Red team, in one world", [red])
        found["red_team"] = read_json(pieces.folder(red.name) / "red.json")
        few = seeds[:SENSITIVE_WORLDS]
        more = sensitivity_jobs(config, few)
        pieces.run("Other prices and other numbers of review slots", more)
        found |= {"sensitivity": sensitivity_rows(pieces, more, few), "sensitive_worlds": few}
    text = write_money_results(found, load_model_gates().confidence)
    options.results.write_text(text, encoding="utf-8")
    print(f"Wrote {options.results.name}")


if __name__ == "__main__":
    main()
