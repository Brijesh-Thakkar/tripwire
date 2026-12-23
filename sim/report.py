"""Runs one development world and writes out/sim-report.md. Every number comes from that run."""

import argparse
import resource
import time
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import polars as pl

from sim.clock import DAY, HOUR
from sim.config import SimConfig, load_seeds, load_world
from sim.economics import load_economics
from sim.labels import Label
from sim.loop import Plan, plan_world
from sim.payments import CHANNELS, IN_SHOP, SHOPPING, Payments
from sim.scorer import Result, best_possible, do_nothing
from sim.shops import Bools, Ints
from sim.tables import fingerprint, hidden_table
from sim.world import World, build_world

OUT = Path(__file__).resolve().parents[1] / "out" / "sim-report.md"


@dataclass(frozen=True)
class Built:
    plan: Plan
    world: World
    payments: Payments
    public: pl.DataFrame
    hidden: pl.DataFrame
    seconds: float
    peak_megabytes: float


def build(config: SimConfig, seed: int) -> Built:
    start = time.perf_counter()
    world = build_world(config, seed)
    plan = plan_world(world)
    seconds = time.perf_counter() - start
    hidden = hidden_table(world, plan.genuine, plan.ids)
    return Built(plan, world, plan.genuine, plan.public, hidden, seconds, peak_megabytes())


def peak_megabytes() -> float:
    """Return the highest memory of this process so far. Linux gives it in kilobytes."""
    return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1_000


@dataclass(frozen=True)
class Check:
    """One measured value beside its target. It passes from `low` to `high`."""

    name: str
    target: str
    measured: float
    low: float
    high: float
    style: str = ".1%"

    @property
    def passes(self) -> bool:
        return self.low <= self.measured <= self.high

    def row(self) -> list[str]:
        accepted = f"{self.low:{self.style}} to {self.high:{self.style}}"
        verdict = "ok" if self.passes else "**MISS**"
        return [self.name, self.target, f"{self.measured:{self.style}}", accepted, verdict]


def about(
    config: SimConfig, name: str, target: float, measured: float, style: str = ".1%"
) -> Check:
    miss = config.accept.relative_miss
    low, high = target * (1 - miss), target * (1 + miss)
    return Check(name, f"{target:{style}}", measured, low, high, style)


def rupees(paise: int) -> str:
    """Write paise as rupees with Indian digit groups, such as ₹10,00,000.00."""
    whole, rest = divmod(paise, 100)
    digits = str(whole)
    head, tail = digits[:-3], digits[-3:]
    groups = [head[max(end - 2, 0) : end] for end in range(len(head), 0, -2)][::-1]
    return f"₹{','.join([*groups, tail])}.{rest:02d}"


def table(header: Sequence[str], rows: Iterable[Sequence[str]]) -> list[str]:
    lines = [header, ["---"] * len(header), *rows]
    return [f"| {' | '.join(line)} |" for line in lines] + [""]


def percentiles(values: Ints, points: Sequence[float]) -> list[int]:
    """Return values that exist in the data, so amounts stay whole paise."""
    return [int(value) for value in np.percentile(values, points, method="nearest")]


def shares(names: Sequence[str], numbers: Ints) -> list[list[str]]:
    counts = np.bincount(numbers, minlength=len(names))
    return [
        [name, f"{count / len(numbers):.1%}"] for name, count in zip(names, counts, strict=True)
    ]


def festival_days(config: SimConfig) -> Bools:
    festive = np.zeros(config.world.days, dtype=np.bool_)
    for festival in config.festivals:
        festive[festival.start_day : festival.end_day] = True
    return festive


def distinct(values: Ints) -> int:
    return len(np.unique(values))


def volume_checks(built: Built) -> list[Check]:
    config, payments = built.world.config, built.payments
    accept = config.accept
    daily = len(payments) / config.world.days
    small = float(np.mean(payments.amount_paise < accept.small_paise))
    median = float(np.median(payments.amount_paise)) / 100
    low_day, high_day = accept.payments_per_day
    low, high = accept.median_paise
    low_share, high_share = accept.small_share
    return [
        Check(
            "Payments a day",
            f"{config.world.payments_per_day:,.0f}",
            daily,
            low_day,
            high_day,
            ",.0f",
        ),
        Check("Median amount in rupees", "500 to 1,000", median, low / 100, high / 100, ",.2f"),
        Check("Payments under ₹50", "4% to 6%", small, low_share, high_share),
    ]


def trait_checks(built: Built) -> list[tuple[Check, Check]]:
    """For each trait: the share of cards that have it, and the share whose payments show it."""
    config, payments = built.world.config, built.payments
    cards = built.world.cards
    count = len(cards)

    def pair(name: str, target: float, has: list[bool], shows: Bools) -> tuple[Check, Check]:
        return (
            about(config, name, target, sum(has) / count),
            about(
                config, f"{name}, shown by payments", target, distinct(payments.card[shows]) / count
            ),
        )

    new = np.array([card.is_new for card in cards])
    return [
        pair("Brand-new card", config.new_cards.share, new.tolist(), new[payments.card]),
        pair(
            "Second device",
            config.second_device.share,
            [card.has_second_device for card in cards],
            payments.second_device,
        ),
        pair(
            "Family device",
            config.households.share,
            [card.household is not None for card in cards],
            payments.family_device,
        ),
        pair(
            "New phone",
            config.new_phone.share,
            [card.new_phone_ms is not None for card in cards],
            payments.new_phone,
        ),
        pair(
            "Trip",
            config.travel.share,
            [card.trip is not None for card in cards],
            payments.travelling,
        ),
        pair(
            "First large purchase",
            config.first_large.share,
            [card.large_purchase_ms is not None for card in cards],
            payments.first_large,
        ),
        pair(
            "Subscriptions",
            config.subscriptions.share,
            [card.subscriptions > 0 for card in cards],
            payments.subscription,
        ),
    ]


def behaviour_checks(built: Built) -> list[Check]:
    world, payments = built.world, built.payments
    config = world.config
    shopping = payments.where(payments.source == SHOPPING)
    sessions = np.unique(np.stack([shopping.card, shopping.session]), axis=1, return_counts=True)[1]
    festive_day = festival_days(config)
    festive = festive_day[payments.time_ms // DAY]
    differs = payments.shipping_differs
    checks = [
        about(
            config,
            "Sessions with 2 to 5 payments",
            config.bursts.share,
            float(np.mean(sessions > 1)),
        ),
        about(
            config,
            "Card checks, of shopping payments",
            config.card_checks.share,
            float(np.mean(shopping.card_check)),
        ),
        about(
            config,
            "Shipping city differs, plain days",
            config.shipping.differs_share,
            float(np.mean(differs[~festive])),
        ),
        about(
            config,
            "Shipping city differs, festivals",
            config.shipping.festival_differs_share,
            float(np.mean(differs[festive])),
        ),
    ]

    daily = np.bincount(payments.time_ms // DAY, minlength=config.world.days)
    # Compare with the same weekdays, because a festival may fall on busier ones.
    weights = np.array(config.activity.weekday_weights)
    weekday = (np.arange(config.world.days) + config.world.start_weekday) % 7
    level = daily / weights[weekday]
    for number, festival in enumerate(config.festivals, start=1):
        days = level[festival.start_day : festival.end_day]
        growth = float(days.mean() / level[~festive_day].mean())
        checks.append(about(config, f"Volume in festival {number}", festival.factor, growth, ".2f"))

    usual = np.array([card.usual_paise for card in world.cards])
    if payments.travelling.any():
        bought = shopping.where(~shopping.card_check)
        level = np.log(bought.amount_paise / usual[bought.card])
        rise = float(np.exp(level[bought.travelling].mean() - level[~bought.travelling].mean()))
        factor = config.travel.amount_factor
        checks.append(about(config, "Amounts on trips, against home", factor, rise, ".2f"))
    if payments.first_large.any():
        times = (payments.amount_paise / usual[payments.card])[payments.first_large]
        miss = config.accept.relative_miss
        low, high = config.first_large.times_usual
        target = f"{low:.0f} to {high:.0f}"
        for name, value in (("Smallest", times.min()), ("Largest", times.max())):
            title = f"{name} first large purchase, times usual"
            band = low * (1 - miss), high * (1 + miss)
            checks.append(Check(title, target, float(value), *band, ".1f"))

    sizes = [len(hostel.cards) for hostel in world.hostels]
    at_hostel = payments.address[payments.hostel_address]
    checks.append(
        Check(
            "Hostels, each with one address",
            str(config.hostels.count),
            float(distinct(at_hostel)),
            config.hostels.count,
            config.hostels.count,
            ".0f",
        )
    )
    low_size, high_size = config.hostels.size
    for name, size in (("Smallest", min(sizes, default=0)), ("Largest", max(sizes, default=0))):
        target = f"{low_size} to {high_size}"
        checks.append(Check(f"{name} hostel, cards", target, size, low_size, high_size, ".0f"))
    return checks


def per_thing(built: Built, column: str) -> Ints:
    """Return the number of cards seen with each device or each address."""
    counts = built.public.group_by(column).agg(pl.col("card_id").n_unique().alias("cards"))
    return counts["cards"].to_numpy().astype(np.int64)


@dataclass(frozen=True)
class Policies:
    """The closed loop with the two reference policies (SIM-9)."""

    built: Built
    nothing: Result
    best: Result
    seconds: float  # for planning and the first run together
    peak_megabytes: float  # after the first run


def run_policies(built: Built) -> Policies:
    economics = load_economics()
    start = time.perf_counter()
    nothing = do_nothing(built.plan, economics)
    seconds = built.seconds + time.perf_counter() - start
    peak = peak_megabytes()
    return Policies(built, nothing, best_possible(built.plan, economics), seconds, peak)


def delay_checks(config: SimConfig, labels: Sequence[Label]) -> list[Check]:
    """Compare the delay of customer reports with the curve in the settings."""
    days = np.array(
        [
            (label.label_known_at - label.happened_ms) / DAY
            for label in labels
            if label.source == "customer" and label.value == "fraud"
        ]
    )
    if not len(days):
        return []
    *points, (last_day, _) = config.labels.report_curve
    return [
        about(config, f"Reported within {day:.0f} days", share, float(np.mean(days <= day)))
        for day, share in points
    ] + [Check("Slowest report in days", f"by {last_day:.0f}", days.max(), 0, last_day, ".1f")]


def write_fraud(policies: Policies) -> tuple[list[str], list[Check]]:
    nothing, best, config = policies.nothing, policies.best, policies.built.world.config
    accept, score = config.accept, nothing.score
    genuine, fraud = score.genuine, score.fraud
    low, high = accept.fraud_rate
    # The labels known at the end of time, long after the world has ended.
    labels = nothing.run.labels.known_at(10 * config.world.days * DAY + 1_000 * DAY)
    checks = [
        Check("Fraud, of all payments", "0.2% to 0.4%", score.fraud_rate, low, high, ".2%"),
        *delay_checks(config, labels),
    ]
    limits = [
        Check(
            "Seconds for one closed-loop world",
            f"under {accept.loop_seconds}",
            policies.seconds,
            0,
            accept.loop_seconds,
            ",.0f",
        ),
        Check(
            "Peak memory in MB",
            f"under {accept.loop_megabytes:,}",
            policies.peak_megabytes,
            0,
            accept.loop_megabytes,
            ",.0f",
        ),
    ]
    header = ["What", "Target", "Measured", "Accepted", "Result"]
    lines = ["## Fraud, with every payment approved (simulated)", ""]
    lines += ["Fraud is more common here than in life, so that tests have enough cases.", ""]
    lines += table(header, [check.row() for check in checks])

    shares = config.fraud.shares
    kinds = [kind for kind in shares if kind in score.by_type]
    lines += ["One world has few attackers, so shares move from seed to seed.", ""]
    lines += table(
        ["Type", "Payments", "Rate", "Share of fraud", "Planned share", "Value (simulated)"],
        [
            [
                kind,
                f"{(tally := score.by_type[kind]).count:,}",
                f"{tally.count / (genuine.count + fraud.count):.4%}",
                f"{tally.count / fraud.count:.1%}",
                f"{shares[kind]:.1%}",
                rupees(tally.paise),
            ]
            for kind in kinds
        ],
    )

    seen = nothing.run.payments.join(nothing.scorer.frauds(), on="payment_id", how="left")
    points = (1, 10, 25, 50, 75, 90, 99)
    rows = []
    for name, chosen in [
        ("Genuine", pl.col("kind").is_null()),
        *((kind, pl.col("kind") == kind) for kind in kinds),
    ]:
        amounts = seen.filter(chosen)["amount_paise"].to_numpy()
        rows.append([name, *(rupees(a) for a in percentiles(amounts, points))])
    lines += ["### Amounts beside genuine ones (simulated)", ""]
    lines += table(["Percentile", *(f"{p}%" for p in points)], rows)

    each = seen.filter(pl.col("kind").is_not_null() & (pl.col("kind") != "F6"))
    used = each.group_by("kind", "attacker").agg(
        pl.col("device_id").n_unique().alias("devices"), pl.col("card_id").n_unique().alias("cards")
    )
    lines += ["### Devices and cards of each attacker", ""]
    lines += ["F6 is left out: real customers pay with their own devices.", ""]
    rows = []
    for kind in kinds:
        mine = used.filter(kind=kind)
        if mine.height:
            row = [kind, f"{mine.height:,}"]
            for column in ("devices", "cards"):
                values = mine[column].to_numpy().astype(np.int64)
                row += [f"{n}" for n in (*percentiles(values, (50,)), values.max())]
            rows.append(row)
    lines += table(["Type", "Attackers", "Devices, median", "most", "Cards, median", "most"], rows)

    lines += ["## Floor and ceiling (simulated, SIM-9)", ""]
    lines += ["Costs over the whole world, with the assumptions of config/economics.yaml.", ""]
    names = ["fraud_losses", "claims", "lost_income", "annoyance", "reviews", "waiting", "total"]
    both = nothing.score, best.score
    lines += table(
        ["Cost", "Do nothing", "Knows the truth"],
        [
            [name.replace("_", " ").capitalize(), *(rupees(getattr(s.costs, name)) for s in both)]
            for name in names
        ]
        + [
            ["Fraud value stopped", *(f"{s.fraud_value_stopped:.1%}" for s in both)],
            ["Genuine payments blocked or held", *(f"{s.false_alarm_rate:.2%}" for s in both)],
        ],
    )
    lines += ["## Speed", ""]
    lines += table(header, [check.row() for check in limits])
    return lines, [*checks, *limits]


def write_report(built: Built, name: str, seed: int) -> str:
    world, payments = built.world, built.payments
    config = world.config
    days = config.world.days
    daily = np.bincount(payments.time_ms // DAY, minlength=days)
    per_card = np.bincount(payments.card, minlength=len(world.cards))
    points = (1, 10, 50, 90, 99)
    spread = [f"{point}%" for point in points]
    volume, traits, behaviour = volume_checks(built), trait_checks(built), behaviour_checks(built)
    header = ["What", "Target", "Measured", "Accepted", "Result"]

    lines = [
        "# Simulator report",
        "",
        f"World `{name}`, seed {seed}. Everything is simulated. Genuine payments come first, as "
        "planned. Fraud follows, from runs of the closed loop.",
        "",
        f"- Time to plan everything: {built.seconds:.1f} s",
        f"- Peak memory of the process: {built.peak_megabytes:,.0f} MB",
        f"- Genuine payments: {len(payments):,}",
        f"- Cards: {len(world.cards):,}, of which {int((per_card > 0).sum()):,} paid at least once",
        f"- SHA-256 of the public table: `{fingerprint(built.public)}`",
        f"- SHA-256 of the hidden table: `{fingerprint(built.hidden)}`",
        "",
        "## Volume and amounts (simulated)",
        "",
        *table(header, [check.row() for check in volume]),
        *table(
            ["Payments a day", "Value"],
            [
                ["Mean", f"{daily.mean():,.0f}"],
                ["Lowest", f"{daily.min():,}"],
                ["Highest", f"{daily.max():,}"],
            ],
        ),
    ]
    amount_points = (*points, 99.9)
    amounts = percentiles(payments.amount_paise, amount_points)
    lines += table(
        ["Amount percentile", "Simulated rupees"],
        [[f"{p}%", rupees(a)] for p, a in zip(amount_points, amounts, strict=True)],
    )

    lines += [
        "## Messy behaviour",
        "",
        "Shares of all cards. A card that pays rarely can have a trait that none of its payments",
        "show, so both shares are given and both are checked.",
        "",
    ]
    rows = []
    for has, shows in traits:
        rows.append([*has.row(), f"{shows.measured:.1%}", shows.row()[-1]])
    lines += table(
        ["Cards with", "Target", "Have it", "Accepted", "Result", "Payments show it", "Result"],
        rows,
    )
    lines += table(header, [check.row() for check in behaviour])

    lines += ["## Payments per card", ""]
    lines += table(
        ["", *spread, "Highest"],
        [["Payments", *(f"{n:,}" for n in percentiles(per_card, points)), f"{per_card.max():,}"]],
    )
    lines += ["## Cards per device and per address", ""]
    rows = []
    for title, column in (("Device", "device_id"), ("Address", "address_id")):
        cards = per_thing(built, column)
        rows.append([title, *(f"{n:,}" for n in percentiles(cards, points)), f"{cards.max():,}"])
    lines += table(["Cards per", *spread, "Highest"], rows)

    lines += ["## Shares of payments", ""]
    lines += table(["Category", "Share"], shares(list(config.categories), payments.category))
    lines += table(["Channel", "Share"], shares(CHANNELS, payments.channel))
    hours = [f"{hour:02d}" for hour in range(24)]
    lines += table(["Hour in India", "Share"], shares(hours, payments.time_ms // HOUR % 24))

    lines += ["## Not a give-away: city tier and age band", ""]
    for title, column in (("City tier", "city_tier"), ("Age band", "age_band")):
        groups = built.public.group_by(column).agg(
            pl.len().alias("count"),
            pl.col("amount_paise").quantile(0.5, "nearest").alias("median"),
            (pl.col("channel") != CHANNELS[IN_SHOP]).mean().alias("online"),
        )
        rows = [
            [str(value), f"{count / len(payments):.1%}", rupees(int(median)), f"{online:.1%}"]
            for value, count, median, online in groups.sort(column).iter_rows()
        ]
        lines += table([title, "Share", "Median amount (simulated)", "Online"], rows)

    fraud_lines, fraud_checks = write_fraud(run_policies(built))
    lines += fraud_lines
    every = [*volume, *(c for pair in traits for c in pair), *behaviour, *fraud_checks]
    missed = [check for check in every if not check.passes]
    lines += ["## Missed targets", ""]
    lines += [
        f"- {check.name}: measured {check.row()[2]}, target {check.target}" for check in missed
    ] or ["None."]
    return "\n".join(lines).rstrip() + "\n"


def main(arguments: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--world", default="full", help='"full", or a file name in config/worlds/')
    parser.add_argument("--seed", type=int, default=load_seeds().development[0])
    parser.add_argument("--out", type=Path, default=OUT)
    options = parser.parse_args(arguments)
    built = build(load_world(options.world), options.seed)
    options.out.parent.mkdir(parents=True, exist_ok=True)
    options.out.write_text(write_report(built, options.world, options.seed), encoding="utf-8")
    print(f"Wrote {options.out}")


if __name__ == "__main__":
    main()
