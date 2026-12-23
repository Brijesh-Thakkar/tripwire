"""Is the estimate of exploration biased, or only noisy? (`python -m experiments.redraw FILE`)

It takes the would-be blocks of one finished run, and draws again and again which of them go
through, with the same chances and a new draw for each card and day. The simulator does not run. The
truth stays the same, so the mean of the estimates must be close to it if the method is right.

Reports arrive late in each repeat too, on the curve of the simulator.
"""

import argparse
import dataclasses
import json
from collections.abc import Sequence
from pathlib import Path

import numpy as np

from experiments.exploration import ESTIMATES, Blocks, blocks_of, estimate_of, sums_of
from learning.log import DAY, Floats
from sim.config import load_world

REPEATS = 20_000


def redraw(blocks: Blocks, age_days: Floats, share: Floats, labels: str, seed: int) -> Floats:
    """Return the sums that the estimates need, one row for each repeat.

    `labels` says what the bank knows on the last day. "all": the truth. "corrected": the reports so
    far, each counted for those still to come, as the code does. "ignored": the reports so far, and
    everything else counts as genuine.
    """
    rng = np.random.default_rng(seed)
    days, reported = zip((0.0, 0.0), *load_world("full").labels.report_curve, strict=True)
    rows = []
    for _ in range(REPEATS):
        # Each covered block is the first of its card and day, so each has a draw of its own.
        through = rng.random(len(blocks.p)) < blocks.chance
        frauds = blocks.is_fraud.astype(np.float64)
        if labels != "all":
            arrived = np.interp(rng.random(len(frauds)), reported, days) <= age_days
            frauds = frauds * arrived / (share if labels == "corrected" else 1.0)
        rows.append(
            sums_of(
                dataclasses.replace(blocks, through=through, frauds=np.where(through, frauds, 0))
            )
        )
    return np.array(rows)


def pooled(sums: Floats, worlds: int) -> Floats:
    """Put several repeats together, as if each were a world of its own."""
    whole = len(sums) // worlds * worlds
    together: Floats = sums[:whole].reshape(-1, worlds, sums.shape[1]).sum(axis=1)
    return together[together[:, 1] > 0]


def main(arguments: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", type=Path)
    world = json.loads(parser.parse_args(arguments).file.read_text(encoding="utf-8"))
    world = world.get("exploration", world)
    blocks = blocks_of([world])
    end, known = load_world("full").world.days * DAY, np.array(world["report_share_by_day"])
    age = (end - np.array(world["blocks"]["time_ms"])) / DAY
    share = np.interp(age, np.arange(len(known)), known)
    truth = float(blocks.is_fraud.mean())
    print(f"{len(blocks.p)} covered blocks, {blocks.through.sum()} went through, truth {truth:.3f}")
    print("As it ran:", {name: round(estimate_of(blocks, name), 3) for name in ESTIMATES})
    print("Labels    Estimate  Worlds  Mean error  Spread  Within 0.05")
    for labels in ("all", "corrected", "ignored"):
        sums = redraw(blocks, age, share, labels, seed=1)
        for method, estimate in ESTIMATES.items():
            for worlds in (1, 6, 20):
                error = estimate(pooled(sums, worlds)) - truth
                print(
                    f"{labels:9} {method:9} {worlds:6} {error.mean():+11.3f} {error.std():7.3f} "
                    f"{np.mean(abs(error) <= 0.05):12.0%}"
                )


if __name__ == "__main__":
    main()
