"""Writes docs/money-dev.md from saved results. No number in that file is written by hand."""

from collections.abc import Mapping
from typing import Any

import numpy as np

from engine.decisions.explore import load_explore_config
from engine.economics import load_economics
from engine.features.values import rupees
from experiments.exploration import MAIN, block_precision, blocks_of
from experiments.money_tables import NAMES, Tables, signed
from experiments.redteam import ATTACKERS, CARDS, TRIES

LABEL = "*Development worlds, simulated rupees.*"


def review_part(tables: Tables) -> list[str]:
    """Is the lead of D3 the cost rule, or only the review team?"""
    return [
        "D1R is D1 with a review band below its cut-off, tuned in the same way. It is here for "
        "information and decides no gate. D1R against D1 shows what having reviewers is worth, and "
        "D3 against D1R what the cost rule adds to that.",
        "",
        *tables.against("D1R", ["D1"]),
        *tables.against("D3", ["D1R"]),
    ]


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
        "- Exploration is off, except in its own section.",
        "",
        "## Every policy",
        "",
        *tables.summary(),
        "### World by world",
        "",
        *tables.against("D3", ["nothing", "D0", "D1", "D2"]),
        *tables.against("D2", ["D1"]),
        *review_part(tables),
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
        *exploration_part(tables),
        *(red_team_part(tables, found["red_team"]) if "red_team" in found else []),
        *(sensitivity_part(tables, found) if "sensitivity" in found else []),
        "## Time and memory",
        "",
        f"One world with all {len(NAMES)} policies took {minutes:.0f} minutes on average and "
        f"{peak:,} MB at most, on the owner's laptop, which was doing other work too.",
    ]
    return "\n".join(lines).rstrip() + "\n"


ESTIMATE_NAMES = {
    "weighted": "Estimate by the bank, weighted outcomes only",
    "robust": "Estimate by the bank, doubly robust",
}


def exploration_part(tables: Tables) -> list[str]:
    worlds = tables.worlds
    explored = [world["exploration"] for world in worlds]
    blocks, later = blocks_of(explored), sum(one["later"] for one in explored)
    extra = [
        one["money"]["cost_paise"] - world["policies"]["D3"]["cost_paise"]
        for one, world in zip(explored, worlds, strict=True)
    ]
    share = sum(extra) / sum(world["policies"]["D3"]["cost_paise"] for world in worlds)
    each = [
        paise / world["policies"]["D3"]["cost_paise"]
        for paise, world in zip(extra, worlds, strict=True)
    ]
    config = load_explore_config()
    rows = [
        ["Would-be blocks that exploration covers", f"{len(blocks.p):,}"],
        ["All payments that D3 or an analyst refused", f"{sum(o['refused'] for o in explored):,}"],
        ["Let through", f"{int(blocks.through.sum()):,}"],
        ["of them fraud", f"{int((blocks.through & blocks.is_fraud).sum()):,}"],
        ["True precision of the covered blocks", f"{blocks.is_fraud.mean():.3f}"],
        ["Later blocks of the same card and day, not covered", f"{later:,}"],
        [
            "True precision of these later blocks",
            f"{sum(o['later_frauds'] for o in explored) / later:.3f}" if later else "none",
        ],
    ]
    for method, name in ESTIMATE_NAMES.items():
        found = block_precision(blocks, tables.confidence, method)
        text = "nothing went through, so no estimate"
        if found:
            low, high = found.precision.low, found.precision.high
            text = f"{found.precision.mean:.3f} ({low:.3f} to {high:.3f}), "
            text += f"error {found.error:+.3f}"
        rows.append([name + (", used by gate G4" if method == MAIN else ""), text])
    rows += [
        ["Extra cost of a world with exploration", signed(float(np.mean(extra)))],
        ["The same, as a share of the cost of D3", f"{share:+.1%}"],
        [
            "Lowest and highest of these shares in one world",
            f"{min(each):+.1%} to {max(each):+.1%}",
        ],
    ]
    models = []
    for number, first in enumerate(worlds[0]["periods"]["D3"]):
        row = [str(first["from_day"])]
        for part in ("without", "with", "d0"):
            values = []
            for world in worlds:
                source = world["exploration"] if part == "with" else world
                period = source["periods"] if part == "with" else source["periods"]["D3"]
                value = period[number]["d0_model" if part == "d0" else "on_d0"]
                if value["average_precision"] is not None:
                    values.append(value["average_precision"])
            row.append(f"{np.mean(values):.3f}" if values else "no fraud")
        models.append(row)
    return [
        "## Exploration",
        "",
        f"D3 again, but a would-be block of at most {rupees(config.highest_amount_paise)} goes "
        f"through with a chance of {config.most:.0%} near the boundary down to {config.least:.0%} "
        "for near-certain fraud. Each card has one draw a day. Exploration stops for the day when "
        f"its expected cost reaches {config.budget_share:.0%} of the expected fraud loss of a day.",
        "",
        "**What the estimate covers:** only payments up to that amount, and only until the day's "
        "budget was used up, and only the first would-be block of each card and day. If that one "
        "is refused, no later one can go through that day, so nobody learns about them. The "
        "interval resamples cards.",
        "",
        "The doubly robust estimate starts from the model's p for all covered blocks, and corrects "
        "it with the weighted outcomes of those that went through. A wrong p does not bias it.",
        "",
        "This is allowed because the money is simulated. A real bank would need sign-off for it.",
        "",
        *tables.table(["Fact", "All worlds"], rows),
        "Average precision of the model on the payments of the run where D0 decides:",
        "",
        *tables.table(
            ["From day", "D3 without exploration", "D3 with exploration", "D0 decides"], models
        ),
    ]


def red_team_part(tables: Tables, red: Mapping[str, Any]) -> list[str]:
    rows = []
    for part, name in (("off", "Off"), ("on", "On")):
        found = [red[part]]
        stolen = [paise for one in found for paise in one["stolen_paise"]]
        tries = sum(sum(one["tries"]) for one in found)
        rows.append(
            [
                name,
                rupees(round(float(np.mean(stolen)))),
                rupees(round(float(np.median(stolen)))),
                rupees(max(stolen)),
                f"{np.mean(np.array(stolen) == 0):.0%}",
                f"{tries:,}",
                f"{sum(one['declined'] for one in found) / tries:.0%}",
                f"{sum(one['held'] for one in found) / tries:.0%}",
            ]
        )
    ratio = [np.mean(red[part]["stolen_paise"]) for part in ("on", "off")]
    head = ["Defence of SEC-4", "Stolen for each card, mean", "Median", "Most", "Nothing stolen"]
    return [
        "## Red team",
        "",
        f"{ATTACKERS} attackers in world {red['world']}, each with {CARDS} stolen cards and up "
        f"to {TRIES} tries. They see only approved or declined, change only amount, timing, "
        "device, merchant and address, and go on with what works best. D3 decides. The "
        "defence is the one of SEC-4: from the third refusal within a day on, each one raises "
        "the risk. With it off, the model still sees refusals among its features. An "
        "analyst's refusal looks like a decline.",
        "",
        *tables.table([*head, "Tries", "Declined", "Held for review"], rows),
        f"With the defence on, the money stolen for each card changed by "
        f"{ratio[0] / ratio[1] - 1:+.0%}.",
        "",
    ]


NAMED = {
    "loss_share": "Bank's share of a loss",
    "annoyance_paise": "Annoying a customer",
    "lost_income_share": "Income lost with a refusal",
    "reviews_per_day": "Review slots a day",
}


def sensitivity_part(tables: Tables, found: Mapping[str, Any]) -> list[str]:
    seeds, points = found["sensitive_worlds"], list(found["sensitivity"])
    usual = load_economics().model_dump()
    main = [world for world in tables.worlds if world["world"] in {str(s) for s in seeds}]
    for name in NAMED:
        points.append(
            {"name": name, "value": usual[name], "worlds": [one["policies"] for one in main]}
        )
    points.sort(key=lambda point: (list(NAMED).index(point["name"]), point["value"]))
    rows, lost = [], []
    for point in points:
        costs = {
            kind: sum(world[kind]["cost_paise"] for world in point["worlds"])
            for kind in ("D0", "D1", "D3")
        }
        name, value = point["name"], point["value"]
        text = rupees(value) if name == "annoyance_paise" else f"{value:.0%}"
        text = f"{value}" if name == "reviews_per_day" else text
        against = [1 - costs["D3"] / costs[other] for other in ("D0", "D1")]
        for other, saved in zip(("D0", "D1"), against, strict=True):
            if saved < 0:
                lost.append(f"{NAMED[name]} at {text}: D3 costs {-saved:.1%} more than {other}")
        rows.append(
            [
                NAMED[name] + (" (default)" if value == usual[name] else ""),
                text,
                *(rupees(round(costs[kind] / len(seeds))) for kind in ("D0", "D1", "D3")),
                *(("" if saved >= 0 else "**loses** ") + f"{saved:+.1%}" for saved in against),
            ]
        )
    head = ["What changes", "Value", "Cost of D0", "D1", "D3", "D3 saves against D0"]
    return [
        "## When the assumptions are wrong",
        "",
        f"One assumption changes at a time, in {len(seeds)} worlds ({', '.join(map(str, seeds))}), "
        "at the ends of each range only, to save time. Left out: a loss share of "
        "75%, an annoyance of ₹500, and 10 slots. **So few worlds show a direction and no more.** "
        "D1 and D3 set themselves again for each price. The rules of D0 were tuned at the default "
        "prices and stay, which is a handicap for D0.",
        "",
        *tables.table([*head, "against D1"], rows),
        "**Where D3 loses:**",
        "",
        *([f"- {one}." for one in lost] or ["- At none of these points, in these worlds."]),
        "",
    ]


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
