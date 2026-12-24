"""Turns the saved money runs into comparisons and tables. Development and test worlds share it."""

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

import numpy as np

from engine.features.values import rupees
from experiments.measure import Interval
from sim.economics import Economics

World = Mapping[str, Any]
RESAMPLES = 10_000
NAMES = {
    "nothing": "Do nothing",
    "D0": "D0 tuned rules",
    "D1": "D1 one cut-off",
    "D1R": "D1R cut-off with reviews",
    "D2": "D2 approve or block",
    "D3": "D3 with reviews",
    "oracle": "Knows the truth",
}


def signed(paise: float) -> str:
    whole = round(paise)
    return ("-" if whole < 0 else "+") + rupees(abs(whole))


def resampled(
    worlds: int, read: Callable[[Any], Any], confidence: float, seed: int = 0
) -> tuple[float, float]:
    """Draw whole worlds again and again, and return the middle part of what `read` says.

    `read` gets a table of world numbers, one row for each resample, and returns one number a row.
    """
    picks = np.random.default_rng([seed, worlds]).integers(0, worlds, (RESAMPLES, worlds))
    low, high = np.quantile(read(picks), [(1 - confidence) / 2, (1 + confidence) / 2])
    return float(low), float(high)


@dataclass(frozen=True)
class Saving:
    """What one policy saves against another. Above 0 means that it costs less."""

    each: tuple[int, ...]  # whole paise, one for each world
    paise: Interval  # the mean of a world
    share: Interval  # of the other policy's cost, over all worlds together


def saving(worlds: Sequence[World], policy: str, other: str, confidence: float) -> Saving:
    mine = np.array([world["policies"][policy]["cost_paise"] for world in worlds])
    theirs = np.array([world["policies"][other]["cost_paise"] for world in worlds])
    each = theirs - mine
    count = len(worlds)
    paise = resampled(count, lambda picks: each[picks].mean(axis=1), confidence)
    share = resampled(
        count, lambda picks: each[picks].sum(axis=1) / theirs[picks].sum(axis=1), confidence
    )
    return Saving(
        tuple(each.tolist()),
        Interval(float(each.mean()), *paise),
        Interval(float(each.sum() / theirs.sum()), *share),
    )


def pooled_false_alarms(worlds: Sequence[World], policy: str) -> float:
    found = [world["policies"][policy] for world in worlds]
    genuine = sum(one["genuine"]["count"] for one in found)
    return float(sum(one["touched"] for one in found) / genuine)


def pooled_value_stopped(worlds: Sequence[World], policy: str) -> float:
    found = [world["policies"][policy] for world in worlds]
    return float(
        sum(one["fraud_blocked_paise"] for one in found) / sum(one["fraud_paise"] for one in found)
    )


def rescored(found: Mapping[str, Any], old: Economics, new: Economics) -> int:
    """Return what the same run would have cost under other prices, in whole paise.

    Only for a policy that does not look at the prices, such as D0. Shares were rounded for each
    payment, so this can be off by a few paise.
    """
    costs = found["costs"]
    lost = costs["lost_income"] * new.lost_income_share / old.lost_income_share
    refused = costs["annoyance"] // old.annoyance_paise
    cost: float = (
        found["fraud_approved_paise"] * new.loss_share
        + found["fraud_approved"] * new.claim_paise
        + lost
        + refused * new.annoyance_paise
        + costs["reviews"]
        + costs["waiting"]
    )
    return round(cost)


class Tables:
    def __init__(self, worlds: Sequence[World], label: str, confidence: float) -> None:
        self.worlds, self.label, self.confidence = worlds, label, confidence

    def table(self, head: Sequence[str], rows: Sequence[Sequence[str]]) -> list[str]:
        """Return a table under the label that every table must have."""
        lines = [self.label, "", f"| {' | '.join(head)} |", f"|{' --- |' * len(head)}"]
        return [*lines, *(f"| {' | '.join(row)} |" for row in rows), ""]

    def names(self) -> list[str]:
        return [name for name in NAMES if name in self.worlds[0]["policies"]]

    def span(self, found: Interval, write: Callable[[float], str]) -> str:
        return f"{write(found.low)} to {write(found.high)}"

    def summary(self) -> list[str]:
        """One row for each policy: its cost, savings, false alarms and the fraud it stopped."""
        rows = []
        for name in self.names():
            costs = [world["policies"][name]["cost_paise"] for world in self.worlds]
            row = [NAMES[name], rupees(round(float(np.mean(costs))))]
            for other in ("nothing", "D0", "D1"):
                if name == other:
                    row.append("")
                    continue
                share = saving(self.worlds, name, other, self.confidence).share
                row.append(f"{share.mean:+.1%} ({self.span(share, lambda x: f'{x:+.1%}')})")
            row.append(f"{pooled_false_alarms(self.worlds, name):.2%}")
            row.append(f"{pooled_value_stopped(self.worlds, name):.1%}")
            reviews = [world["policies"][name]["reviews"] for world in self.worlds]
            row.append(f"{np.mean(reviews):,.0f}")
            rows.append(row)
        head = ["Policy", "Cost of a world", "Saved against doing nothing", "against D0"]
        head += ["against D1", "Real false alarms", "Fraud value stopped", "Reviews in a world"]
        return self.table(head, rows)

    def by_world(self) -> list[str]:
        names, rows = self.names(), []
        for world in self.worlds:
            costs = [rupees(world["policies"][name]["cost_paise"]) for name in names]
            rows.append([str(world["world"]), *costs])
        return self.table(["World", *(NAMES[name] for name in names)], rows)

    def parts(self) -> list[str]:
        """Where the money goes, as the mean of a world."""
        parts = list(self.worlds[0]["policies"]["D0"]["costs"])
        rows = []
        for name in self.names():
            found = [world["policies"][name]["costs"] for world in self.worlds]
            means = [rupees(round(float(np.mean([one[part] for one in found])))) for part in parts]
            rows.append([NAMES[name], *means])
        return self.table(["Policy", *(part.replace("_", " ") for part in parts)], rows)

    def types(self) -> list[str]:
        """The share of the value of each fraud type that was stopped."""
        policies = [name for name in self.names() if name not in ("nothing", "oracle")]
        kinds = sorted(
            {
                kind
                for w in self.worlds
                for name in policies
                for kind in w["policies"][name]["by_type"]
            }
        )
        rows = []
        for name in policies:
            row = [NAMES[name]]
            for kind in kinds:
                found = [w["policies"][name]["by_type"].get(kind) for w in self.worlds]
                paid = sum(one["paise"] for one in found if one)
                stopped = sum(one["blocked_paise"] for one in found if one)
                row.append(f"{stopped / paid:.0%}" if paid else "none")
            rows.append(row)
        return self.table(["Policy", *kinds], rows)

    def against(self, policy: str, others: Sequence[str]) -> list[str]:
        """The paired comparison, world by world."""
        rows = []
        for other in others:
            found = saving(self.worlds, policy, other, self.confidence)
            rows.append(
                [
                    f"{NAMES[policy]} against {NAMES[other]}",
                    signed(found.paise.mean),
                    self.span(found.paise, signed),
                    f"{found.share.mean:+.1%}",
                    self.span(found.share, lambda x: f"{x:+.1%}"),
                    f"{sum(one > 0 for one in found.each)} of {len(found.each)}",
                    "yes" if found.paise.excludes_zero else "no",
                ]
            )
        level = f"{self.confidence:.0%} interval"
        head = ["Saved", "Mean of a world", level, "Share of the cost", level, "Worlds won"]
        return self.table([*head, "Interval excludes 0"], rows)

    def blindness(self) -> list[str]:
        """Average precision and predicted loss of each time between two trainings."""
        rows = []
        for policy in ("D1", "D1R", "D2", "D3"):
            for number, first in enumerate(self.worlds[0]["periods"][policy]):
                every = [world["periods"][policy][number] for world in self.worlds]
                row = [NAMES[policy], str(first["from_day"])]
                for part in ("own", "on_d0", "d0_model"):
                    found = [one[part]["average_precision"] for one in every]
                    precise = [value for value in found if value is not None]
                    row.append(f"{np.mean(precise):.3f}" if precise else "no fraud")
                for part in ("own", "on_d0", "d0_model"):
                    predicted, actual = np.sum(
                        [np.sum(one[part]["bands"], axis=0) for one in every], axis=0
                    )
                    row.append(f"{predicted / actual - 1:+.0%}" if actual else "no fraud")
                rows.append(row)
        head = ["Policy", "From day", "Precision, own run", "its model on the D0 run"]
        head += ["model trained on the D0 run", "Predicted loss, own run"]
        head += ["its model on the D0 run", "model trained on the D0 run"]
        return self.table(head, rows)
