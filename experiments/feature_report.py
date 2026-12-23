"""Describes every feature on one development world, and writes out/feature-report.md.

This only describes the data. The simulator is frozen and is not changed because of it (SIM-5).
"""

import argparse
import resource
import time
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import polars as pl

from engine.features.registry import Registry, load_registry
from engine.features.values import FLOATS, Missing
from experiments.bridge import first_day_ms
from experiments.closed_loop import FeaturePolicy
from experiments.giveaway import auc_of
from sim.config import load_seeds, load_world
from sim.economics import load_economics
from sim.loop import plan_world
from sim.scorer import score_policy
from sim.world import build_world

OUT = Path(__file__).resolve().parents[1] / "out"
POINTS = (5, 50, 95)


@dataclass(frozen=True)
class Timing:
    payments: int
    run_seconds: float
    store_seconds: float
    peak_megabytes: float


def run(world: str, seed: int, folder: Path, registry: Registry) -> tuple[pl.DataFrame, Timing]:
    """Return the saved features of every payment, with everything approved, and its true kind."""
    config = load_world(world)
    begin = time.perf_counter()
    plan = plan_world(build_world(config, seed))
    policy = FeaturePolicy(registry, first_day_ms(config), folder)
    result = score_policy(plan, policy, load_economics())
    policy.save()
    seconds = time.perf_counter() - begin
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1_000
    frauds = result.scorer.frauds().select("payment_id", "kind")
    saved = pl.read_parquet(folder / "day-*.parquet")
    return saved.join(frauds, on="payment_id", how="left"), Timing(
        policy.payments, seconds, policy.seconds, peak
    )


def describe(rows: pl.DataFrame, registry: Registry) -> list[str]:
    is_fraud = rows["kind"].is_not_null().to_numpy()
    lines = [
        "| Feature | no history | no answer | genuine 5 / 50 / 95% | fraud 5 / 50 / 95% | AUC |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for feature in registry.features:
        values = rows[feature.name].to_numpy().astype(np.float64)
        style = ",.3f" if feature.type in FLOATS else ",.0f"
        cells = []
        for group in (values[~is_fraud], values[is_fraud]):
            real = group[group >= 0]
            points = np.percentile(real, POINTS, method="nearest") if len(real) else []
            cells.append(" / ".join(f"{point:{style}}" for point in points) or "none")
        missing = [np.mean(values == code) for code in (Missing.NO_HISTORY, Missing.NO_ANSWER)]
        auc = auc_of(values[is_fraud], values[~is_fraud])
        lines.append(
            f"| {feature.name} | {missing[0]:.1%} | {missing[1]:.1%} "
            f"| {cells[0]} | {cells[1]} | {auc:.3f} |"
        )
    return lines


def write_report(
    rows: pl.DataFrame, timing: Timing, registry: Registry, world: str, seed: int
) -> str:
    frauds = rows["kind"].is_not_null().sum()
    each = timing.store_seconds / timing.payments * 1e6
    lines = [
        "# Feature report",
        "",
        f"Everything is simulated. World `{world}`, development seed {seed}, every payment "
        f"approved, so the refusal counts are always 0. {timing.payments:,} payments, of which "
        f"{frauds:,} are fraud. Amounts are in paise and durations in milliseconds.",
        "",
        "AUC is the chance that a random fraud has a higher value than a random genuine payment. "
        "0.5 says nothing, and far below 0.5 is as useful as far above. A missing value counts "
        "as lower than every real one. Percentiles leave missing values out. Categories are "
        "positions in a list, so their AUC means little.",
        "",
        f"- Whole run: {timing.run_seconds:,.0f} seconds, with a peak of "
        f"{timing.peak_megabytes:,.0f} MB, simulator included",
        f"- Feature store alone: {timing.store_seconds:,.1f} seconds, {each:,.0f} microseconds "
        f"for each payment, {each * 0.5:,.1f} seconds for 500,000",
        "",
        *describe(rows, registry),
    ]
    return "\n".join(lines) + "\n"


def main(arguments: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--world", default="full")
    parser.add_argument("--seed", type=int, default=load_seeds().development[0])
    parser.add_argument("--out", type=Path, default=OUT)
    options = parser.parse_args(arguments)
    if options.seed not in load_seeds().development:
        parser.error("only development seeds may be described")
    registry = load_registry()
    folder = options.out / "features" / f"{options.world}-{options.seed}"
    rows, timing = run(options.world, options.seed, folder, registry)
    text = write_report(rows, timing, registry, options.world, options.seed)
    (options.out / "feature-report.md").write_text(text, encoding="utf-8")
    print(text)


if __name__ == "__main__":
    main()
