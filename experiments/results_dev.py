"""Writes docs/results-dev.md from saved results. No number in that file is written by hand."""

from collections.abc import Callable, Mapping, Sequence
from typing import Any

import numpy as np

from engine.features.values import rupees
from experiments.measure import Interval, ModelGates, paired_interval
from learning.settings import Settings

LABEL = "*Development worlds, simulated.*"
World = Mapping[str, Any]
MAIN = ("M0", "M1", "M2", "M3")
LATE = ("M3-L0", "M3-L0-delay", "M3", "M3-L1", "M3-L2")


def percent(value: float, digits: int = 1) -> str:
    return f"{value:.{digits}%}"


def table(head: Sequence[str], rows: Sequence[Sequence[str]]) -> list[str]:
    """Return a table with the label that every table must have."""
    lines = [LABEL, "", f"| {' | '.join(head)} |", f"|{' --- |' * len(head)}"]
    return [*lines, *(f"| {' | '.join(row)} |" for row in rows), ""]


class Results:
    def __init__(self, found: Mapping[str, Any], settings: Settings, gates: ModelGates) -> None:
        self.found = found
        self.settings = settings
        self.gates = gates
        self.worlds: list[World] = found["worlds"]
        self.names = {
            "M0": "M0 tuned rules (D0)",
            "M0-old": "M0 before the better search",
            **found["names"],
        }

    def each(self, model: str, read: Callable[[Any], float]) -> list[float]:
        return [float(read(world["models"][model])) for world in self.worlds]

    def mean_of(self, model: str, measure: str, place: int) -> float:
        return float(np.mean(self.each(model, lambda one: one[measure][place])))

    def precision(self, model: str) -> list[float]:
        return self.each(model, lambda one: one["average_precision"])

    def difference(self, one: str, other: str) -> Interval:
        pairs = zip(self.precision(one), self.precision(other), strict=True)
        return paired_interval([a - b for a, b in pairs], self.gates.confidence)

    def errors(self, model: str, part: str = "bands") -> tuple[float, list[float]]:
        """Return predicted against actual loss, pooled over worlds: overall and by band."""
        bands = np.sum([world["models"][model][part] for world in self.worlds], axis=0)
        return loss_errors(bands)

    # The parts of the page

    def world_rows(self) -> list[str]:
        rows = []
        for world in self.worlds:
            money, floor = world["money"], world["money_without_rules"]
            rows.append(
                [
                    str(world["seed"]),
                    f"{world['payments']:,}",
                    f"{world['frauds']:,}",
                    percent(world["frauds"] / world["payments"], 2),
                    f"{world['frauds_refused_by_rules']:,}",
                    percent(money["false_alarm_rate"], 2),
                    percent(money["fraud_value_stopped"]),
                    f"{money['reviews']:,}",
                    rupees(floor["cost_paise"]),
                    rupees(money["cost_paise"]),
                ]
            )
        head = [
            "World",
            "Payments",
            "Fraud",
            "Fraud rate",
            "Fraud refused",
            "False alarms",
            "Fraud value stopped",
            "Reviews",
            "Cost, no rules",
            "Cost, D0",
        ]
        return table(head, rows)

    def old_and_new_rows(self) -> list[str]:
        """Compare D0 before and after the better search, both in the closed loop."""
        rows, parts = [], ("money_old_rules", "money")
        for world in self.worlds:
            old, new = (world[part] for part in parts)
            rows.append(
                [
                    str(world["seed"]),
                    rupees(old["cost_paise"]),
                    rupees(new["cost_paise"]),
                    f"{new['cost_paise'] / old['cost_paise'] - 1:+.1%}",
                    *(percent(one["false_alarm_rate"], 2) for one in (old, new)),
                    *(percent(one["fraud_value_stopped"]) for one in (old, new)),
                ]
            )
        old_total, new_total = (sum(w[part]["cost_paise"] for w in self.worlds) for part in parts)

        def mean(part: str, name: str) -> float:
            return float(np.mean([world[part][name] for world in self.worlds]))

        change = f"{new_total / old_total - 1:+.1%}"
        rows.append(
            [
                "**All, or mean**",
                rupees(old_total),
                rupees(new_total),
                f"**{change}**",
                *(percent(mean(part, "false_alarm_rate"), 2) for part in parts),
                *(percent(mean(part, "fraud_value_stopped")) for part in parts),
            ]
        )
        head = ["World", "Cost, old D0", "Cost, new D0", "Change"]
        head += ["False alarms, old", "new", "Fraud value stopped, old", "new"]
        return table(head, rows)

    def points_rows(self) -> list[str]:
        old, new = self.found["old_rules"], self.found["chosen"]["rules"]
        rows = [
            [name, str(old["points"].get(name, "not there")), str(points)]
            for name, points in new["points"].items()
        ]
        rows += [[f"**{cut} from**", str(old[cut]), str(new[cut])] for cut in ("hold", "block")]
        return table(["Rule", "Old points", "New points"], rows)

    def precision_rows(self, models: Sequence[str]) -> list[str]:
        rows = []
        for model in models:
            values = self.precision(model)
            cells = [f"{value:.3f}" for value in values]
            rows.append([self.names[model], *cells, f"**{np.mean(values):.3f}**"])
        return table(["Model", *(str(w["seed"]) for w in self.worlds), "Mean"], rows)

    def difference_rows(self, pairs: Sequence[tuple[str, str]]) -> list[str]:
        rows = []
        for one, other in pairs:
            each = [a - b for a, b in zip(self.precision(one), self.precision(other), strict=True)]
            found = self.difference(one, other)
            rows.append(
                [
                    f"{self.names[one]}, minus {self.names[other]}",
                    f"{found.mean:+.3f}",
                    f"{found.low:+.3f} to {found.high:+.3f}",
                    f"{sum(value > 0 for value in each)} of {len(each)}",
                    "yes" if found.excludes_zero else "no",
                ]
            )
        level = percent(self.gates.confidence, 0)
        head = ["Difference in average precision", "Mean", f"{level} interval", "Worlds above 0"]
        return table([*head, "Interval excludes 0"], rows)

    def value_rows(self, models: Sequence[str]) -> list[str]:
        rows = []
        for model in models:
            cells = [
                percent(self.mean_of(model, "value_caught", n))
                for n in range(len(self.gates.false_alarm_points))
            ]
            rows.append([self.names[model], *cells])
        points = [f"At {percent(at)} false alarms" for at in self.gates.false_alarm_points]
        return table(["Model", *points], rows)

    def type_rows(self, models: Sequence[str]) -> list[str]:
        kinds = sorted({kind for w in self.worlds for kind in w["models"]["M0"]["caught_by_type"]})
        rows = []
        for model in models:
            cells = []
            for kind in kinds:
                pairs = [
                    w["models"][model]["caught_by_type"].get(kind, [0, 0]) for w in self.worlds
                ]
                hit, total = np.sum(pairs, axis=0)
                cells.append(f"{percent(hit / total, 0)}" if total else "none")
            rows.append([self.names[model], *cells])
        totals = [
            sum(w["models"]["M0"]["caught_by_type"].get(kind, [0, 0])[1] for w in self.worlds)
            for kind in kinds
        ]
        rows.append(["Frauds in all worlds", *(f"{total:,}" for total in totals)])
        return table(["Model", *kinds], rows)

    def card_rows(self, models: Sequence[str]) -> list[str]:
        tops = self.gates.cards_per_day
        rows = [
            [
                self.names[model],
                *(percent(self.mean_of(model, "card_precision", n)) for n in range(len(tops))),
            ]
            for model in models
        ]
        return table(["Model", *(f"Top {top} cards a day" for top in tops)], rows)

    def method_rows(self) -> list[str]:
        found = self.found["calibrations"]
        rows = []
        for kind, losses in found["tail_log_loss"].items():
            overall, bands = loss_errors(np.sum(found["bands"][kind], axis=0))
            name = f"**{kind}** (chosen)" if kind == found["chosen"] else kind
            cells = [f"{np.mean(losses):.4f}", f"{overall:+.1%}", *(f"{b:+.1%}" for b in bands)]
            rows.append([name, *cells])
        tail = percent(self.settings.calibration.tail_share, 0)
        return table(["Method", f"Log loss, riskiest {tail}", "All amounts", *self.bands()], rows)

    def bands(self) -> list[str]:
        edges = [f"{edge // 100:,}" for edge in self.gates.band_edges_paise]
        between = [f"₹{a} to ₹{b}" for a, b in zip(edges[:-1], edges[1:], strict=True)]
        return [f"Under ₹{edges[0]}", *between, f"₹{edges[-1]} and above"]

    def loss_rows(self, models: Sequence[str]) -> list[str]:
        rows = []
        for model in models:
            for part, who in (("bands", "all payments"), ("bands_approved", "approved by D0")):
                overall, bands = self.errors(model, part)
                cells = [f"{overall:+.1%}", *(f"{band:+.1%}" for band in bands)]
                rows.append([f"{self.names[model]}: {who}", *cells])
        return table(["Predicted against actual fraud loss", "All amounts", *self.bands()], rows)

    def amounts_rows(self) -> list[str]:
        bands = np.sum([world["models"]["M3"]["bands"] for world in self.worlds], axis=0)
        rows = [
            [name, rupees(int(predicted)), rupees(int(actual))]
            for name, (predicted, actual) in zip(self.bands(), bands, strict=True)
        ]
        return table(["M3, all worlds together", "Predicted loss", "Actual loss"], rows)

    def set_rows(self) -> list[str]:
        """Describe the training sets of the first world."""
        rows = []
        for name in ("M3", "M3-L2"):
            for one in self.found["stories"][name][0]:
                for part in one["sets"]:
                    rows.append(
                        [
                            "L0, L0 with the delay, LC" if name == "M3" else "L1 and L2",
                            part["source"],
                            str(one["cut_off_day"]),
                            f"{part['payments']:,}",
                            f"{part['frauds']:,}",
                            part["sha256"][:12],
                        ]
                    )
        head = ["Method", "Source", "Cut-off day", "Payments", "Known fraud", "SHA-256"]
        return table(head, rows)

    def shared_card_rows(self) -> list[str]:
        facts = [world["reported_share"] for world in self.worlds]

        def mean(name: str) -> float:
            return float(np.mean([one[name] for one in facts]))

        rows = [
            ["AUC of device_reported_card_share", f"{mean('auc'):.3f}"],
            ["Genuine payments with a value above 0", percent(mean("genuine_above_zero"))],
            ["Fraud with a value above 0", percent(mean("fraud_above_zero"))],
            [
                "Of those genuine payments, made with a card that was itself reported before",
                percent(mean("of_those_genuine_by_a_reported_card")),
            ],
            [
                "AUC without any payment of a card that was reported before",
                f"{mean('auc_without_reported_cards'):.3f}",
            ],
        ]
        return table(["Fact", "Mean of the worlds"], rows)

    def gate_rows(self) -> list[str]:
        gates, rows = self.gates, []
        for other in ("M0", "M1"):
            found = self.difference("M3", other)
            fine = found.low > 0
            rows.append(
                [
                    f"M3 beats {self.names[other]} on average precision, interval above 0",
                    f"{found.mean:+.3f} ({found.low:+.3f} to {found.high:+.3f})",
                    "would hold" if fine else "**would fail**",
                ]
            )
        overall, bands = self.errors("M3")
        fine = abs(overall) <= gates.loss_error_max
        limit = percent(gates.loss_error_max, 0)
        rows.append(
            [
                f"Predicted fraud loss within {limit} of actual, overall",
                f"{overall:+.1%}",
                "would hold" if fine else "**would fail**",
            ]
        )
        limit = percent(gates.band_loss_error_max, 0)
        for name, error in zip(self.bands(), bands, strict=True):
            fine = abs(error) <= gates.band_loss_error_max
            rows.append(
                [
                    f"The same within {limit}: {name}",
                    f"{error:+.1%}",
                    "would hold" if fine else "**would fail**",
                ]
            )
        return table(["Condition of G3", "On the development worlds", "Preview"], rows)

    def links_verdict(self) -> str:
        found = self.difference("M3", "M3-rewired")
        numbers = f"{found.mean:+.3f}, {found.low:+.3f} to {found.high:+.3f}"
        if found.low > 0:
            return (
                f"Real links beat rewired ones on these worlds ({numbers}). The test worlds must "
                "confirm it before any claim is made."
            )
        return (
            f"**Real links do not beat rewired links** ({numbers}). So no claim is made for links "
            "as a source of model quality."
        )

    def features_verdict(self) -> str:
        found = self.difference("M3", "M2")
        numbers = f"{found.mean:+.3f}, {found.low:+.3f} to {found.high:+.3f}"
        if found.low > 0:
            return f"The link features as a group help ({numbers})."
        if found.high < 0:
            return f"**The link features as a group make the model worse** ({numbers})."
        return f"**Adding the link features makes no clear difference** ({numbers})."

    def example_lines(self) -> list[str]:
        lines = []
        for one in self.found["showcase"]["examples"]:
            lines += [
                f"### {one['title']}",
                "",
                f"- **Amount:** {one['amount']}. **p:** {one['probability']:.4f}. "
                f"**Flagged at 0.5% false alarms:** {'yes' if one['flagged'] else 'no'}. "
                f"**Truth:** {one['truth']}",
                f"- Raw score {one['raw']:.4f}. Base and contributions add up to "
                f"{one['sum_of_contributions']:.4f}",
                "- What an analyst reads:",
                *(f"  - {text} ({size:+.2f})" for text, size in one["for_analyst"]),
                f"- What the customer reads: “{one['for_customer']}”",
                "",
            ]
        return lines

    def trial_rows(self) -> list[str]:
        rows = []
        for step, trials in self.found["rule_trials"].items():
            cheapest = min(trials, key=lambda one: (one["cost_paise"], one["trial"]))
            for one in trials:
                points = " ".join(str(value) for value in one["points"].values())
                rows.append(
                    [
                        step,
                        f"**{one['trial']}** (kept)" if one is cheapest else str(one["trial"]),
                        points,
                        f"{one['hold']} / {one['block']}",
                        rupees(one["cost_paise"]),
                        percent(one["false_alarm_rate"], 2),
                    ]
                )
        head = ["Step", "Trial", "Points, in the order of rules.yaml", "Hold / block", "Cost"]
        return table([*head, "False alarms"], rows)


def loss_errors(bands: Any) -> tuple[float, list[float]]:
    """Return how far the predicted loss is from the actual one, overall and for each band."""
    predicted, actual = np.asarray(bands, dtype=np.float64).T
    each = [float(p / a - 1) if a else float("nan") for p, a in zip(predicted, actual, strict=True)]
    return float(predicted.sum() / actual.sum() - 1), each


def write_results(found: Mapping[str, Any], settings: Settings, gates: ModelGates) -> str:
    page = Results(found, settings, gates)
    chosen, timing = found["chosen"], found["showcase"]["timing"]
    seeds = ", ".join(map(str, found["seeds"]))
    links = ("M3", "M2"), ("M3", "M3-rewired"), ("M3-rewired", "M2")
    lines = [
        "# Results on the development worlds",
        "",
        "Written by `make train-dev` from saved results. Do not edit by hand.",
        "",
        "**These are not the headline results.** Everything here is simulated, on the development "
        f"worlds (seeds {seeds}), days 61 to 120. The settings of the rules, of the "
        "models and of the calibration were chosen on the same worlds, so the numbers are "
        "optimistic. Gate G3 is decided later, on the sealed test worlds. Fraud types F7 and F8 "
        "exist only there.",
        "",
        "In the simulator fraud is far more common than in life.",
        "",
        "## How it was measured",
        "",
        "- The rules (D0) decide every payment of every world. Each model is trained on days 1 to "
        "60, and again every 14 days, on the saved features and the labels that had arrived. It "
        "scores the payments up to the next training and decides nothing. So all models face the "
        "same payments.",
        "- Truth comes from the simulator's scorer, also for payments that D0 refused.",
        "- Each interval treats one world as one observation. **Six worlds give wide "
        "intervals.** A difference whose interval includes 0 is not proven.",
        f"- Unless a row says otherwise, a model learns with LC and uses {chosen['calibration']} "
        "calibration. LC was chosen on these worlds, after L2 had failed the preview of G3 "
        "([tuning-log.md](tuning-log.md)).",
        "- The settings of the models come from an earlier search, made with L2 and the old D0. "
        "They were not searched again.",
        "",
        "## The worlds and the rules",
        "",
        "False alarms, value stopped and costs are those of D0 in the closed loop. Rupees are "
        "simulated.",
        "",
        *page.world_rows(),
        "### A fairer opponent",
        "",
        "The old D0 was the best of 30 random sets of points. The new one comes from small changes "
        "around it, and has three more rules about recent refusals. Both ran in the closed loop.",
        "",
        *page.old_and_new_rows(),
        *page.precision_rows(["M0-old", "M0"]),
        *page.points_rows(),
        "## Average precision",
        "",
        *page.precision_rows(MAIN),
        *page.difference_rows([("M3", "M0"), ("M3", "M1"), ("M2", "M1"), ("M3", "M2")]),
        "## Share of fraud value caught",
        "",
        "The cut-off of each model is set on the scored payments themselves, so that every model "
        "has the same false-alarm rate. Payments with equal scores are flagged together or not at "
        "all, which costs the rules most, because they have few different scores.",
        "",
        *page.value_rows([*MAIN, "backup"]),
        "## Share of frauds caught by type, at 0.5% false alarms",
        "",
        *page.type_rows(MAIN),
        "## Card precision",
        "",
        "The share of the riskiest cards of a day that really had a fraud on that day.",
        "",
        *page.card_rows(MAIN),
        "## Calibration",
        "",
        "Above 0 means that too much loss was predicted. The method was chosen by the first "
        "column, as fixed before the first result.",
        "",
        *page.method_rows(),
        *page.loss_rows(["M1", "M2", "M3", "backup"]),
        *page.amounts_rows(),
        "## Late labels (LAB-4)",
        "",
        "- **L0** calls every payment without a report genuine, in training and in calibration.",
        "- **L0 with the delay** trains in the same way. Its calibration counts each report for "
        "those that are still to come.",
        "- **LC**, the main method, does that too, and adds the payments that analysts refused to "
        "the calibration, each as the estimated share of refusals that are really fraud.",
        "- **L1** trains only on payments that are 30 days old, and on all reports.",
        "- **L2** averages the L1 model with one that learned from analysts.",
        "",
        *page.precision_rows(LATE),
        *page.difference_rows([("M3", name) for name in LATE if name != "M3"]),
        *page.value_rows(LATE),
        *page.loss_rows(LATE),
        "The training sets of the first world:",
        "",
        *page.set_rows(),
        "## Links and the shuffled-links test (ML-5)",
        "",
        page.features_verdict(),
        "",
        page.links_verdict(),
        "",
        "Rewiring gives each card other devices and addresses, but the same number of them. It "
        "cannot change how many merchants or devices a card has, so those counts stay.",
        "",
        *page.precision_rows(["M2", "M3-rewired", "M3"]),
        *page.difference_rows(links),
        "## How much M3 leans on two features of busy cards",
        "",
        "For information only. A low `card_count_7d` or `card_merchants_7d` points to fraud, "
        "because the simulator picks victims evenly among all cards while genuine payments come "
        "mostly from busy ones. The model card says more.",
        "",
        *page.precision_rows(["M3", "M3-fewer"]),
        *page.difference_rows([("M3", "M3-fewer")]),
        "## Why device_reported_card_share points the wrong way",
        "",
        "Whole worlds, days 1 to 120.",
        "",
        *page.shared_card_rows(),
        "## Three decisions",
        "",
        f"From the bundle of world {found['seeds'][0]}, days 117 to 120. Fixed rules pick them.",
        "",
        LABEL,
        "",
        *page.example_lines(),
        "## Time to score and explain one payment",
        "",
        f"One core, one payment at a time, from feature values to p and reasons, "
        f"{sum(found['showcase']['trees'])} trees, {timing['payments']:,} payments. Without the "
        "feature store, the network and Kafka. Measured on the owner's laptop, which was doing "
        "other work too.",
        "",
        *table(
            ["p50", "p95", "p99"],
            [[f"{timing[name]:.2f} ms" for name in ("p50_ms", "p95_ms", "p99_ms")]],
        ),
        "## Preview of gate G3",
        "",
        "**A preview and not a pass.** The gate uses the 20 sealed test worlds.",
        "",
        *page.gate_rows(),
        "## Every trial of the rules",
        "",
        "Judged by the true cost of all days. The first two steps use the do-nothing run, and the "
        "last one the run in which the old D0 decides, so costs compare only within a step. The "
        "first trial of the random points is what was written by hand. The search of the models is "
        "in [tuning-log.md](tuning-log.md).",
        "",
        *page.trial_rows(),
    ]
    return "\n".join(lines).rstrip() + "\n"
