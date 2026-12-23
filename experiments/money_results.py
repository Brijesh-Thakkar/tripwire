"""Writes docs/money-dev.md from saved results. No number in that file is written by hand."""

from collections.abc import Mapping
from typing import Any

import numpy as np

from engine.features.values import rupees
from experiments.money_tables import NAMES, Tables

LABEL = "*Development worlds, simulated rupees.*"


def settings_rows(tables: Tables) -> list[str]:
    rows = []
    for world in tables.worlds:
        one, two, three = (world["policies"][kind]["settings"] for kind in ("D1", "D2", "D3"))
        cut_off = one["cut_off"]
        rows.append(
            [
                str(world["world"]),
                f"{cut_off:.3f}" if cut_off < 1 else "never blocks",
                rupees(two["touch_price_paise"]),
                rupees(three["touch_price_paise"]),
                rupees(three["slot_price"]["base_paise"]),
            ]
        )
    head = ["World", "D1: blocks from p", "D2: price of touching a customer"]
    return tables.table([*head, "D3: the same", "D3: base price of a slot"], rows)


def write_money_results(found: Mapping[str, Any], confidence: float) -> str:
    worlds = found["worlds"]
    tables = Tables(worlds, LABEL, confidence)
    minutes = np.mean([world["seconds"]["all"] for world in worlds]) / 60
    peak = max(world["peak_megabytes"] for world in worlds)
    lines = [
        "# Money on the development worlds",
        "",
        "Written by `make money-dev` from saved results. Do not edit by hand.",
        "",
        "**These are not the headline results.** Rupees are simulated. They come from our "
        "simulator and the assumptions in [economics.yaml](../config/economics.yaml). The rules, "
        "the models and D3 itself were chosen on these same worlds, so the numbers are "
        "optimistic. Gate G4 "
        "is decided on the sealed test worlds, which also hold the fraud types F7 and F8.",
        "",
        "In the simulator fraud is far more common than in life.",
        "",
        "## How it was measured",
        "",
        "- Every policy faces the same people with the same plans, in the closed loop. On days 1 "
        "to 60 D0 decides for all of them. Costs count from day 61 to 120, and come from the "
        "simulator's truth, never from the model's p.",
        "- D1, D2 and D3 use the same model, M3. Each bank learns only from its own records, and "
        "trains again every 14 days. Cut-offs and prices are set on its own days before day 61.",
        f"- An interval resamples whole worlds, {confidence:.0%}. **Six worlds are few,** so such "
        "an interval is too narrow rather than too wide.",
        "- Exploration is off.",
        "",
        "## Every policy",
        "",
        *tables.summary(),
        "### World by world",
        "",
        *tables.against("D3", ["nothing", "D0", "D1", "D2"]),
        *tables.against("D2", ["D1"]),
        *tables.against("D1", ["D0"]),
        *tables.by_world(),
        "### Where the money goes",
        "",
        "The mean of a world.",
        "",
        *tables.parts(),
        "### Share of the fraud value that was stopped, by type",
        "",
        *tables.types(),
        "## What each bank set for itself before day 61",
        "",
        *settings_rows(tables),
        "## Does the model go blind?",
        "",
        "What a model blocks brings no label. So for each time between two trainings, the model of "
        "each policy is judged on its own run and on the payments of the run where D0 decides. The "
        "last column of each kind is a model that learned from that D0 run. If the policy's model "
        "falls behind it on the same payments, its own blocks are blinding it. In its own run the "
        "fraudsters react to other decisions, so the first column compares other payments.",
        "",
        *tables.blindness(),
        *blind_verdicts(tables),
        "",
        "## Time and memory",
        "",
        f"One world with all {len(NAMES)} policies took {minutes:.0f} minutes on average and "
        f"{peak:,} MB at most, on the owner's laptop, which was doing other work too.",
    ]
    return "\n".join(lines).rstrip() + "\n"


def blind_verdicts(tables: Tables) -> list[str]:
    """Say plainly whether the models fell behind, from the last three times."""
    lines = []
    for policy in ("D1", "D2", "D3"):
        gaps = []
        for world in tables.worlds:
            for one in world["periods"][policy][-3:]:
                pair = [one[part]["average_precision"] for part in ("on_d0", "d0_model")]
                if None not in pair:
                    gaps.append(pair[0] - pair[1])
        mean = float(np.mean(gaps))
        verdict = "**It falls behind.**" if mean < -0.01 else "It does not fall behind clearly."
        lines.append(
            f"- {NAMES[policy]}: from the third training on, average precision is {mean:+.3f} "
            f"against the model that learned from the D0 run. {verdict}"
        )
    return lines
