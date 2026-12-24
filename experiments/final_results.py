"""Decides gates G3 and G4 (section 12 of docs/PRD.md) and writes docs/results.md.

A failed condition is written just as clearly as one that holds. No number is written by hand.
"""

import tomllib
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Annotated, Any

import numpy as np
from pydantic import Field

from engine.features.values import rupees
from engine.strict import Strict
from experiments.exploration import block_precision, blocks_of
from experiments.measure import Interval, load_model_gates, paired_interval
from experiments.money_results import exploration_part, review_part
from experiments.money_tables import NAMES, Tables, pooled_false_alarms, saving, signed
from experiments.results_dev import loss_errors
from sim.config import CONFIG_DIR

LABEL = "*Sealed test worlds, simulated.*"
Limit = Annotated[float, Field(gt=0, lt=1)]
World = Mapping[str, Any]


class MoneyGates(Strict):
    false_alarm_max: Limit
    exploration_error_max: Limit


def load_money_gates(path: Path = CONFIG_DIR / "gates.toml") -> MoneyGates:
    return MoneyGates.model_validate(tomllib.loads(path.read_text(encoding="utf-8"))["money"])


def condition(text: str, found: str, passed: bool) -> dict[str, Any]:
    return {"text": text, "found": found, "passed": bool(passed)}


def difference(worlds: Sequence[World], one: str, other: str, confidence: float) -> Interval:
    """Return by how much one model beats another on average precision, world by world."""
    pairs = [[w["models"][name]["average_precision"] for name in (one, other)] for w in worlds]
    return paired_interval([a - b for a, b in pairs], confidence)


def band_names(edges: Sequence[int]) -> list[str]:
    names = [f"under {rupees(edges[0])}"]
    names += [
        f"{rupees(low)} to {rupees(high)}" for low, high in zip(edges[:-1], edges[1:], strict=True)
    ]
    return [*names, f"{rupees(edges[-1])} and more"]


def model_gate(worlds: Sequence[World]) -> list[dict[str, Any]]:
    """G3: M3 beats M0 and M1, and its predicted fraud loss is right."""
    gates, rows = load_model_gates(), []
    for other in ("M0", "M1"):
        found = difference(worlds, "M3", other, gates.confidence)
        rows.append(
            condition(
                f"M3 beats {other} on average precision, {gates.confidence:.0%} interval above 0",
                f"{found.mean:+.3f} ({found.low:+.3f} to {found.high:+.3f})",
                found.low > 0,
            )
        )
    overall, bands = loss_errors(
        np.sum([world["models"]["M3"]["bands"] for world in worlds], axis=0)
    )
    limit = gates.loss_error_max
    text = f"Predicted fraud loss within {limit:.0%} of actual, overall"
    rows.append(condition(text, f"{overall:+.1%}", abs(overall) <= limit))
    limit = gates.band_loss_error_max
    for name, error in zip(band_names(gates.band_edges_paise), bands, strict=True):
        shown = "no fraud in this band" if np.isnan(error) else f"{error:+.1%}"
        text = f"The same within {limit:.0%} for payments {name}"
        rows.append(condition(text, shown, abs(error) <= limit))
    return rows


def money_gate(worlds: Sequence[World]) -> list[dict[str, Any]]:
    """G4: D3 costs less than D0 and D1 at a fair false-alarm rate, and exploration is honest."""
    confidence, limits, rows = load_model_gates().confidence, load_money_gates(), []
    for other in ("D0", "D1"):
        found = saving(worlds, "D3", other, confidence)
        rows.append(
            condition(
                f"D3 costs less than {other}, {confidence:.0%} interval above 0",
                f"{signed(found.paise.mean)} a world ({signed(found.paise.low)} to "
                f"{signed(found.paise.high)}), {found.share.mean:+.1%}, simulated",
                found.paise.low > 0,
            )
        )
    alarms = pooled_false_alarms(worlds, "D3")
    text = f"Real false-alarm rate of D3 at most {limits.false_alarm_max:.2%}, pooled"
    rows.append(condition(text, f"{alarms:.3%}", alarms <= limits.false_alarm_max))
    text = f"Exploration's estimate within {limits.exploration_error_max} of the true precision"
    estimate = block_precision(blocks_of([world["exploration"] for world in worlds]), confidence)
    if estimate is None:
        rows.append(condition(text, "nothing went through, so no estimate", False))
    else:
        said = f"{estimate.precision.mean:.3f} against {estimate.truth:.3f}, {estimate.error:+.3f}"
        close = abs(estimate.error) <= limits.exploration_error_max
        rows.append(condition(text, said, close))
    return rows


def gates_of(worlds: Sequence[World]) -> dict[str, list[dict[str, Any]]]:
    return {"G3": model_gate(worlds), "G4": money_gate(worlds)}


def gate_lines(tables: Tables, gates: Mapping[str, Any]) -> list[str]:
    lines = []
    for gate, rows in gates.items():
        passed = all(one["passed"] for one in rows)
        failed = sum(not one["passed"] for one in rows)
        verdict = "PASSED" if passed else f"FAILED, {failed} of {len(rows)} conditions"
        table = [
            [one["text"], one["found"], "PASS" if one["passed"] else "**FAIL**"] for one in rows
        ]
        lines += [f"### {gate}: {verdict}", ""]
        lines += tables.table(["Condition", "Found", "Result"], table)
    return lines


def model_rows(tables: Tables) -> list[str]:
    rows, confidence = [], load_model_gates().confidence
    for name in ("M0", "M1", "M2", "M3"):
        each = [world["models"][name]["average_precision"] for world in tables.worlds]
        row = [name, f"{np.mean(each):.3f}", f"{min(each):.3f} to {max(each):.3f}"]
        if name == "M3":
            row.append("")
        else:
            found = difference(tables.worlds, "M3", name, confidence)
            row.append(f"{found.mean:+.3f} ({found.low:+.3f} to {found.high:+.3f})")
        rows.append(row)
    return tables.table(["Model", "Average precision, mean", "Range", "Lead of M3"], rows)


def write_final_results(found: Mapping[str, Any]) -> str:
    worlds, confidence = found["worlds"], load_model_gates().confidence
    tables = Tables(worlds, LABEL, confidence)
    title = "# Results on the sealed test worlds"
    if found["rehearsal"]:
        title = "# REHEARSAL WITH FAKE SEEDS, NOT A RESULT"
    minutes = float(np.mean([world["seconds"]["all"] for world in worlds])) / 60
    lines = [
        title,
        "",
        "Written by `make final-eval`. Do not edit by hand.",
        "",
        f"**All rupees are simulated.** They come from {len(worlds)} worlds of our own simulator "
        "and from the assumptions in [economics.yaml](../config/economics.yaml), not from a bank. "
        "The seeds were sealed and their hash was committed before any model existed. Rules, "
        "models and policies were chosen on six other worlds and frozen "
        "([eval-freeze.json](../config/eval-freeze.json)). Here the fraud rate, the attack mix and "
        "the noise differ, and the fraud types F7 and F8 are new.",
        "",
        f"This is run {found['run']}. Every run is in [test-set-log.md](test-set-log.md).",
        "",
        "In the simulator fraud is far more common than in life.",
        "",
        "## The gates",
        "",
        *gate_lines(tables, found["gates"]),
        "## Every policy",
        "",
        "Days 61 to 120, in the closed loop, without exploration. Costs come from the simulator's "
        f"truth. Intervals resample whole worlds, {confidence:.0%}.",
        "",
        *tables.summary(),
        *tables.against("D3", ["nothing", "D0", "D1", "D2"]),
        *review_part(tables),
        "### World by world",
        "",
        *tables.by_world(),
        "### Where the money goes",
        "",
        "The mean of a world.",
        "",
        *tables.parts(),
        "### Share of the fraud value that was stopped, by type",
        "",
        *tables.types(),
        "## The models",
        "",
        "On the payments of the run where D0 decides, with the same payments for every model.",
        "",
        *model_rows(tables),
        "## Does the model go blind?",
        "",
        *tables.blindness(),
        *exploration_part(tables),
        "## Time",
        "",
        f"One world with all {len(NAMES)} policies took {minutes:.0f} minutes on average.",
    ]
    return "\n".join(lines).rstrip() + "\n"
