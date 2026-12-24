"""Turns saved scores into measures for each world, and picks what the development worlds decide."""

import json
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

import numpy as np

from engine.features.registry import load_registry
from engine.rules import Rules, TunedRules, load_rule_book
from engine.scoring.calibration import Floats
from experiments.compare import scored
from experiments.giveaway import auc_of
from experiments.measure import (
    ModelGates,
    Scored,
    average_precision,
    card_precision,
    caught_by_type,
    load_model_gates,
    losses_by_band,
    tail_log_loss,
    value_caught,
)
from experiments.worlds import World, load_world_run
from learning.log import DAY, Ints, Log
from learning.settings import CalibrationKind, load_settings

BY_TYPE_AT = 0.005  # ML-3 and DEC-1: the false-alarm rate that the project aims for


def scoring_rows(log: Log, first_day: int) -> Ints:
    return np.arange(np.searchsorted(log.time_ms, first_day * DAY), len(log.ids))


def compare_calibrations(
    folders: Sequence[Path], scores: Sequence[Path], first_day: int, out: Path
) -> None:
    """Judge each calibration of M3 on the riskiest payments of every world. The lowest mean wins.

    The simulator's truth may choose a setting here, because these are development worlds.
    """
    settings, gates = load_settings(), load_model_gates()
    methods = settings.calibration.methods
    losses: dict[CalibrationKind, list[float]] = {kind: [] for kind in methods}
    bands: dict[CalibrationKind, list[list[list[int]]]] = {kind: [] for kind in methods}
    for number, (folder, saved) in enumerate(zip(folders, scores, strict=True)):
        world = load_world_run(folder, number)
        payments = scored(world, scoring_rows(world.log, first_day))
        with np.load(saved / "scores.npz") as score:
            raw = score["raw"]
            for kind in methods:
                p, share = score[kind], settings.calibration.tail_share
                losses[kind].append(tail_log_loss(payments, raw, p, share))
                bands[kind].append(losses_by_band(payments, p, gates.band_edges_paise))
    mean = {kind: float(np.mean(values)) for kind, values in losses.items()}
    chosen = min(methods, key=lambda kind: mean[kind])
    found = {"chosen": chosen, "tail_log_loss": losses, "bands": bands}
    (out / "calibration.json").write_text(json.dumps(found, indent=1), encoding="utf-8")


def measure(payments: Scored, score: Floats, gates: ModelGates) -> dict[str, Any]:
    """Return every measure that needs only an order, so the rules can be measured too."""
    return {
        "average_precision": average_precision(payments, score),
        "value_caught": [value_caught(payments, score, at) for at in gates.false_alarm_points],
        "caught_by_type": caught_by_type(payments, score, BY_TYPE_AT),
        "card_precision": [card_precision(payments, score, top) for top in gates.cards_per_day],
    }


def measure_world(
    folder: Path,
    nothing: Path,
    before: Path,
    seed: int,
    scores: Mapping[str, Path],
    kind: CalibrationKind,
    tuned: TunedRules,
    old: TunedRules,
    first_day: int,
    out: Path,
) -> None:
    gates, world = load_model_gates(), load_world_run(folder, seed)
    rows = scoring_rows(world.log, first_day)
    payments = scored(world, rows)
    rules = Rules(load_rule_book(), tuned, load_registry())
    points = rules.scores(world.log.values[rows]).astype(np.float64)
    earlier = Rules(load_rule_book().without_refusals(), old, load_registry())
    first = earlier.scores(world.log.values[rows]).astype(np.float64)
    models = {
        "M0": measure(payments, points, gates),
        "M0-old": measure(payments, first, gates),
    }
    for name, saved in scores.items():
        with np.load(saved / "scores.npz") as score:
            p = score[kind]
        edges = gates.band_edges_paise
        models[name] = measure(payments, p, gates) | {
            "bands": losses_by_band(payments, p, edges),
            "bands_approved": losses_by_band(payments, p, edges, payments.approved),
        }
    found = {
        "seed": seed,
        "payments": len(rows),
        "frauds": int(payments.is_fraud.sum()),
        "frauds_refused_by_rules": int((payments.is_fraud & ~payments.approved).sum()),
        "money": read_json(folder / "truth" / "money.json"),
        "money_old_rules": read_json(before / "truth" / "money.json"),
        "money_without_rules": read_json(nothing / "truth" / "money.json"),
        "models": models,
        "reported_share": reported_share_facts(world),
    }
    (out / "measures.json").write_text(json.dumps(found, indent=1), encoding="utf-8")


def reported_share_facts(world: World) -> dict[str, float]:
    """Explain why device_reported_card_share is a little higher for genuine payments.

    The suspected reason: customers go on using a card that they reported, on their own phone.
    """
    log, labels = world.log, world.log.labels
    share = log.values[:, log.columns(["device_reported_card_share"])[0]].astype(np.float64)
    fraud = world.truth.is_fraud
    # When the bank first heard of a fraud on each card.
    first = np.full(int(world.truth.card.max()) + 1, np.iinfo(np.int64).max)
    news = labels.is_fraud & ~labels.by_analyst
    np.minimum.at(first, world.truth.card[labels.row[news]], labels.known_ms[news])
    after_report = log.time_ms >= first[world.truth.card]
    genuine_above = ~fraud & (share > 0)
    kept = ~after_report
    return {
        "auc": auc_of(share[fraud], share[~fraud]),
        "genuine_above_zero": float(np.mean(share[~fraud] > 0)),
        "fraud_above_zero": float(np.mean(share[fraud] > 0)),
        "of_those_genuine_by_a_reported_card": float(np.mean(after_report[genuine_above])),
        "auc_without_reported_cards": auc_of(share[fraud & kept], share[~fraud & kept]),
    }


def read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))
