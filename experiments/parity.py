"""Replays the same payments through both feature stores and compares every value (FEAT-4).

The payments are simulated, with some refused. On top come the cases that break naive stores:
payments sent again, equal times, IDs that are not in order of time, a busy device that overflows,
payments exactly on the edge of a window, and a gap that outlives every window.

tests/integration/test_features.py runs it beside a real Valkey, and `make parity` runs it with
50,000 payments.
"""

import random
import time
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass, field
from itertools import pairwise

from engine.features.payment import Payment
from engine.features.registry import Registry
from engine.features.risk import FraudReport, RiskJob
from engine.features.store import FeatureStore
from engine.features.values import DAY, FLOATS, HOUR, MINUTE, Missing
from experiments.bridge import first_day_ms, to_payment, to_report
from sim.config import SimConfig, load_config
from sim.economics import load_economics
from sim.loop import plan_world
from sim.policy import Action
from sim.records import PublicPayment
from sim.scorer import ApproveEverything, score_policy
from sim.world import build_world

RELATIVE_GAP = 1e-9  # allowed for ratios and shares. Everything else must be equal
SEED = 1001  # a development world
BURST = 700  # payments of the busy device: more than the 500 that are kept
PER_CARD = 20  # payments of one card in 30 days, as in the full world
EDGES = (MINUTE, 10 * MINUTE, HOUR, DAY, 7 * DAY, 30 * DAY)


@dataclass(frozen=True)
class Step:
    at_ms: int
    payment: Payment
    refused: bool = False


@dataclass(frozen=True)
class Workload:
    steps: list[Step]  # in order of time
    reports: list[FraudReport]


class RefuseSome(ApproveEverything):
    """Refuses about 1 payment in 32. The choice means nothing, but it is always the same."""

    def decide(self, payment: PublicPayment) -> Action:
        return "block" if payment.payment_id.endswith("a") else "approve"


def world_config(cards: int) -> SimConfig:
    """Return a world with few mobile addresses, so that some are hubs, and with much fraud."""
    days = 40
    return load_config(
        {
            "world": {"cards": cards, "days": days, "payments_per_day": cards * 8_000 / 12_000},
            "festivals": [{"start_day": 10, "days": 2, "factor": 2.0}],
            "hostels": {"count": 2, "size": [24, 30]},
            "network": {"mobile_addresses": 24},
            "fraud": {"rate": 0.05},
        }
    )


def build_workload(count: int) -> Workload:
    """Return exactly `count` steps."""
    rng = random.Random(SEED)  # noqa: S311, this picks test cases and no secrets
    config = world_config(max(count // PER_CARD, 200))
    start = first_day_ms(config)
    result = score_policy(plan_world(build_world(config, SEED)), RefuseSome(), load_economics())
    refused = set(
        result.run.outcomes.filter(result.run.outcomes["outcome"] == "block")["payment_id"]
    )
    steps = [
        Step(start + row.time_ms, to_payment(row), row.payment_id in refused)
        for row in map(PublicPayment._make, result.run.payments.iter_rows())
    ]
    again, edges = count // 25, count // 50
    steps = steps[: count - BURST - again - edges - count // 20]
    if len(steps) < count // 2:
        raise ValueError(f"{count} payments are too few for all the cases")
    # Every third payment happens on a whole minute, so many share one time.
    steps = [
        Step(s.at_ms // MINUTE * MINUTE, s.payment, s.refused) if number % 3 == 0 else s
        for number, s in enumerate(steps)
    ]
    originals = list(steps)
    steps += _burst(originals, rng)
    steps += [
        _renamed(old, rng, old.at_ms + rng.choice(EDGES) + rng.choice((-1, 0, 1)))
        for old in rng.sample(originals, edges)
    ]
    steps += [
        Step(old.at_ms + rng.choice((0, 5, HOUR, DAY - 1, DAY, 3 * DAY)), old.payment)
        for old in rng.sample(originals, again)
    ]
    # After more than 30 quiet days, everybody comes back without a history.
    quiet = max(step.at_ms for step in steps) + 31 * DAY
    late = rng.sample(originals, count - len(steps))
    steps += [_renamed(old, rng, quiet + place * MINUTE) for place, old in enumerate(late)]
    steps.sort(key=lambda step: step.at_ms)
    reports = [to_report(label, start) for label in result.run.labels.known_at(2**62)]
    return Workload(steps, reports)


def _renamed(old: Step, rng: random.Random, at_ms: int) -> Step:
    """Return a new payment like an old one, with an ID that is not in order of time."""
    name = "".join(rng.choices("abcdefghijklmnopqrstuvwxyz234567", k=16))
    return Step(at_ms, old.payment._replace(payment_id=f"pay_{name}"), old.refused)


def _burst(originals: Sequence[Step], rng: random.Random) -> list[Step]:
    """One device and address pay with many cards within an hour."""
    middle = originals[len(originals) // 2]
    device, address = middle.payment.device_id, middle.payment.address_id
    found = []
    for place, old in enumerate(rng.choices(originals, k=BURST)):
        step = _renamed(old, rng, middle.at_ms + place // 2 * 10_000)
        payment = step.payment._replace(device_id=device, address_id=address)
        found.append(Step(step.at_ms, payment, step.refused))
    return found


@dataclass
class Comparison:
    payments: int = 0
    values: int = 0
    widest_gap: float = 0.0  # relative, of ratios and shares
    differences: list[str] = field(default_factory=list)
    cases: Counter[str] = field(default_factory=Counter)
    seconds: dict[str, float] = field(default_factory=dict)

    @property
    def passes(self) -> bool:
        return self.payments > 0 and not self.differences and all(self.cases.values())


CASES = (
    "payments sent again",
    "times equal to the one before",
    "IDs smaller than the one before",
    "histories that are full",
    "hubs",
    "values without history",
    "values from the label tables",
    "refusals counted",
    "gaps over 30 days",
)


def compare(
    first: FeatureStore, second: FeatureStore, work: Workload, registry: Registry
) -> Comparison:
    """Send every step to both stores. The label tables are refreshed hourly and daily."""
    result = Comparison(cases=Counter(dict.fromkeys(CASES, 0)))
    job, stores = RiskJob(registry), (first, second)
    seconds = [0.0, 0.0]
    job.reported(work.reports)
    names = {name: place for place, name in enumerate(registry.names)}
    is_float = [feature.type in FLOATS for feature in registry.features]
    hour = day = -1
    for step in work.steps:
        now = step.at_ms
        if now // HOUR != hour:
            hour = now // HOUR
            shares = job.device_shares(now)
            for store in stores:
                store.load_device_risk(shares, now)
        if now // DAY != day:
            day = now // DAY
            rates = job.merchant_rates(now)
            for store in stores:
                store.load_merchant_risk(rates, now)
        answers = []
        for place, store in enumerate(stores):
            begin = time.perf_counter()
            answers.append(store.observe(step.payment, now))
            seconds[place] += time.perf_counter() - begin
            if step.refused:
                store.decline(step.payment, now)
        one, two = answers
        job.paid(step.payment, now)
        result.payments += 1
        result.values += len(one.values)
        if one._replace(values=()) != two._replace(values=()):
            result.differences.append(f"{one.payment_id}: {one[1:2]} {two[1:2]}, or repeated")
        for name, a, b, rough in zip(registry.names, one.values, two.values, is_float, strict=True):
            if a == b:
                continue
            gap = abs(a - b) / max(abs(a), abs(b))
            if rough and min(a, b) >= 0 and gap <= RELATIVE_GAP:
                result.widest_gap = max(result.widest_gap, gap)
            else:
                result.differences.append(f"{one.payment_id} {name}: {a!r} and {b!r}")
        cases, row = result.cases, one.values
        cases["payments sent again"] += one.repeated
        cases["histories that are full"] += row[names["device_history_full"]] == 1
        cases["hubs"] += row[names["address_is_hub"]] == 1
        cases["values without history"] += Missing.NO_HISTORY in row
        cases["values from the label tables"] += row[names["device_reported_card_share"]] > 0
        cases["refusals counted"] += row[names["card_declines_1d"]] > 0
    for old, new in pairwise(work.steps):
        result.cases["times equal to the one before"] += old.at_ms == new.at_ms
        result.cases["IDs smaller than the one before"] += (
            new.payment.payment_id < old.payment.payment_id
        )
        result.cases["gaps over 30 days"] += new.at_ms - old.at_ms > 30 * DAY
    result.seconds = {"first": seconds[0], "second": seconds[1]}
    return result


def describe(result: Comparison) -> str:
    lines = [
        f"{result.payments:,} payments, {result.values:,} values compared",
        f"different values: {len(result.differences):,}",
        f"widest relative gap of a ratio: {result.widest_gap:.1e} (allowed: {RELATIVE_GAP:.0e})",
        *(f"  {number:>7,} {case}" for case, number in result.cases.items()),
        *(f"  {text}" for text in result.differences[:20]),
        "PASS" if result.passes else "FAIL",
    ]
    return "\n".join(lines)
