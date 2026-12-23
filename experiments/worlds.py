"""Runs one world under one rule, and saves what the bank saw apart from the truth.

The log goes to learning/. The truth goes to another folder, which only experiments/ reads.
"""

import json
from collections.abc import Sequence
from dataclasses import asdict, dataclass
from pathlib import Path

import numpy as np
import polars as pl
from numpy.typing import NDArray

from engine.features.registry import Registry
from experiments.bridge import first_day_ms
from experiments.closed_loop import FeaturePolicy, Rule
from learning.log import Log, load_log, save_log
from sim.config import SimConfig
from sim.economics import load_economics
from sim.labels import Label
from sim.loop import plan_world
from sim.policy import Action
from sim.scorer import score_policy
from sim.world import build_world

# The risk job needs the first two, and the store needs one counter for merchants.
ALWAYS = ("device_reported_card_share", "merchant_fraud_rate", "merchant_count_10m")


def only(registry: Registry, names: Sequence[str]) -> Registry:
    """Return a registry with these features, which is faster to compute than all of them."""
    wanted = {*names, *ALWAYS}
    kept = tuple(feature for feature in registry.features if feature.name in wanted)
    return Registry(settings=registry.settings, features=kept)


def run_and_save(
    config: SimConfig,
    seed: int,
    registry: Registry,
    rule: Rule,
    last_resort: Action,
    folder: Path,
    from_day: int = 0,
) -> None:
    """Write the log, the public payments, the truth and the money of one run."""
    plan = plan_world(build_world(config, seed))
    days = folder / "days"
    policy = FeaturePolicy(registry, first_day_ms(config), days, rule, last_resort)
    result = score_policy(plan, policy, load_economics(), from_day)
    policy.save()
    run = result.run
    payments = run.payments.join(run.outcomes, on="payment_id", maintain_order="left", how="left")
    # Labels that arrive after the end are kept with their time, as the simulator does.
    known = run.labels.known_at(2**62)
    labels = pl.DataFrame(known, schema=list(Label._fields), orient="row")
    files = sorted(days.glob("day-*.parquet"))
    save_log(folder / "log", registry.names, map(pl.read_parquet, files), payments, labels)
    payments.write_parquet(folder / "public.parquet")
    truth = folder / "truth"
    truth.mkdir(exist_ok=True)
    result.scorer.frauds().write_parquet(truth / "frauds.parquet")
    score = result.score
    money = {
        "cost_paise": score.costs.total,
        "costs": asdict(score.costs),
        "false_alarm_rate": score.false_alarm_rate,
        "fraud_value_stopped": score.fraud_value_stopped,
        "reviews": score.reviews,
    }
    (truth / "money.json").write_text(json.dumps(money, indent=2), encoding="utf-8")


@dataclass(frozen=True)
class Truth:
    """What really happened, for scoring only. Learning code never receives it."""

    kind: NDArray[np.str_]  # empty for a genuine payment
    card: NDArray[np.int64]  # a number for each card

    @property
    def is_fraud(self) -> NDArray[np.bool_]:
        found: NDArray[np.bool_] = self.kind != ""
        return found


@dataclass(frozen=True)
class World:
    seed: int
    log: Log
    truth: Truth


def load_world_run(folder: Path, seed: int) -> World:
    public = pl.read_parquet(folder / "public.parquet", columns=["payment_id", "card_id"])
    frauds = pl.read_parquet(folder / "truth" / "frauds.parquet").select("payment_id", "kind")
    rows = public.join(frauds, on="payment_id", how="left", maintain_order="left")
    return World(
        seed=seed,
        log=load_log(folder / "log"),
        truth=Truth(
            kind=rows["kind"].fill_null("").to_numpy().astype(np.str_),
            card=rows["card_id"].rank("dense").to_numpy().astype(np.int64),
        ),
    )
