"""Builds one bundle from a development world, times it, and explains three of its decisions."""

import json
import os
import subprocess
import time
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import numpy as np
import polars as pl
import xgboost as xgb

from engine.features.registry import Registry, load_registry
from engine.features.values import rupees
from engine.scoring.bundle import Bundle, load_bundle
from engine.scoring.explain import explain
from experiments.compare import rounds, scored
from experiments.findings import BY_TYPE_AT
from experiments.measure import flagged
from experiments.pieces import REPO
from experiments.worlds import World, load_world_run
from learning.bundle import save_bundle
from learning.recipes import Recipe, request_only
from learning.settings import CalibrationKind, load_settings
from learning.train import train
from sim.config import Schedule

TIMED = 3_000
WARM_UP = 200


def commit() -> str:
    """Return the commit that the code came from, and say so if there were changes on top."""

    def git(*words: str) -> str:
        done = subprocess.run(  # noqa: S603 - fixed words, no input from anybody
            ["/usr/bin/git", *words], cwd=REPO, check=True, capture_output=True, text=True
        )
        return done.stdout.strip()

    changed = git("status", "--porcelain", "--untracked-files=no")
    return git("rev-parse", "HEAD") + (" with uncommitted changes" if changed else "")


def showcase(
    folder: Path,
    seed: int,
    recipe: Recipe,
    kind: CalibrationKind,
    schedule: Schedule,
    days: int,
    metrics: Mapping[str, Any],
    out: Path,
) -> None:
    registry, settings = load_registry(), load_settings()
    world = load_world_run(folder, seed)
    last = rounds(world.log, schedule, days)[-1]
    small = recipe.model_copy(update={"features": request_only(registry)})
    main, backup = (
        train(world.log, one, last.cut_off_ms, registry, settings) for one in (recipe, small)
    )
    source = {
        "world": f"development world {seed}, simulated",
        "cut_off_ms": last.cut_off_ms,
        "data_sha256": {"main": main.data_sha256, "backup": backup.data_sha256},
        "recipe": recipe.model_dump(mode="json"),
        "commit": commit(),
        "xgboost": xgb.__version__,
    }
    save_bundle(
        out / "bundle", main.finished(kind), backup.finished(kind), source, metrics, registry
    )
    bundle = load_bundle(out / "bundle", registry)
    first = np.arange(last.start, last.stop)
    exact = exact_values(folder, world, first, registry)
    top = settings.reasons.top
    found = {
        "bundle_sha256": bundle.sha256,
        "bundle_bytes": sum(file.stat().st_size for file in (out / "bundle").rglob("*.*")),
        "trees": [part.booster.num_boosted_rounds() for part in bundle.main.parts],
        "examples": examples(world, bundle, registry, first, exact, top),
        "timing": timing(bundle, registry, exact[:TIMED], top),
    }
    (out / "showcase.json").write_text(
        json.dumps(found, indent=1, ensure_ascii=False), encoding="utf-8"
    )


def exact_values(
    folder: Path, world: World, rows: np.ndarray[Any, np.dtype[np.int64]], registry: Registry
) -> list[list[float]]:
    """Return the features as they were saved with each decision, not as rounded for training."""
    ids = [world.log.ids[row].decode() for row in rows]
    wanted = pl.LazyFrame({"payment_id": ids})
    saved = pl.scan_parquet(folder / "days" / "day-*.parquet")
    table = wanted.join(saved, on="payment_id", how="left", maintain_order="left").collect()
    return [list(row) for row in table.select(registry.names).iter_rows()]


def examples(
    world: World,
    bundle: Bundle,
    registry: Registry,
    rows: np.ndarray[Any, np.dtype[np.int64]],
    exact: list[list[float]],
    top: int,
) -> list[dict[str, Any]]:
    """Pick three payments by a fixed rule, not by how good they look."""
    payments = scored(world, rows)
    p = bundle.main.probability(world.log.values[rows])
    hit, fraud = flagged(payments, p, BY_TYPE_AT), payments.is_fraud
    amount = payments.amount_paise
    picks = {
        "Fraud caught: the highest p of all fraud": np.where(fraud & hit, p, -1.0),
        "Fraud missed: the largest amount, first-party fraud (F6) left out": np.where(
            fraud & ~hit & (payments.kind != "F6"), amount, -1.0
        ),
        "False alarm: the highest p of all genuine payments": np.where(~fraud & hit, p, -1.0),
    }
    found = []
    for title, order in picks.items():
        place = int(np.argmax(order))
        if order[place] < 0:
            continue  # a tiny world may not have one
        one = explain(bundle.main, registry, exact[place], top)
        found.append(
            {
                "title": title,
                "amount": rupees(int(amount[place])),
                "probability": one.probability,
                "flagged": bool(hit[place]),
                "truth": str(payments.kind[place]) or "genuine",
                "raw": one.raw,
                "sum_of_contributions": one.base + sum(one.contributions),
                "for_analyst": [[r.text, r.contribution] for r in one.for_analyst],
                "for_customer": one.for_customer,
            }
        )
    return found


def timing(
    bundle: Bundle, registry: Registry, exact: list[list[float]], top: int
) -> dict[str, Any]:
    """Time one payment after another on one core, from feature values to reasons."""
    allowed = os.sched_getaffinity(0)
    os.sched_setaffinity(0, {max(allowed)})
    try:
        seconds = []
        for number, values in enumerate([*exact[:WARM_UP], *exact]):
            begin = time.perf_counter()
            explain(bundle.main, registry, values, top)
            if number >= WARM_UP:
                seconds.append(time.perf_counter() - begin)
    finally:
        os.sched_setaffinity(0, allowed)
    p50, p95, p99 = np.percentile(np.array(seconds) * 1_000, [50, 95, 99])
    return {"payments": len(seconds), "p50_ms": p50, "p95_ms": p95, "p99_ms": p99}
