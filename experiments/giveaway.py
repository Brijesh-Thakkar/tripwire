"""Proves that the simulated data does not give fraud away (SIM-6).

Two questions, over the six development worlds with every payment approved:

1. Does any single raw field separate fraud from genuine payments too well?
2. Can a model tell fraud from the form of the data alone: the characters and order of IDs, the
   milliseconds, and how amounts are rounded? Size may carry a signal, so each fraud is compared
   with genuine payments of about the same amount.

The folds are whole worlds. Every world has other IDs, so a model cannot simply remember one.
"""

import argparse
import tomllib
from collections.abc import Iterable, Sequence
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
from multiprocessing import get_context
from pathlib import Path
from typing import Any

import numpy as np
import polars as pl
from numpy.typing import NDArray
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.metrics import roc_auc_score
from threadpoolctl import threadpool_limits

from sim.config import CONFIG_DIR, SimConfig, load_config, load_seeds
from sim.economics import load_economics
from sim.ids import ID_LENGTH
from sim.loop import plan_world
from sim.scorer import do_nothing
from sim.world import build_world

OUT = Path(__file__).resolve().parents[1] / "out" / "giveaway-report.md"
IDS = ("payment_id", "card_id", "device_id", "merchant_id", "address_id", "email_domain_id")
NUMBERS = ("time_ms", "amount_paise", "card_age_days")
CATEGORIES = ("merchant_category", "city_tier", "age_band", "channel", "shipping_city_matches")
THREADS = 2
GENUINE = "genuine"
ALL = "all fraud"

Floats = NDArray[np.float64]
Bools = NDArray[np.bool_]


@dataclass(frozen=True)
class Limits:
    field_auc_max: float
    format_auc_max: float
    matches: int
    bands_per_doubling: int
    sample_seed: int
    trees: int


def load_limits(path: Path = CONFIG_DIR / "gates.toml") -> Limits:
    return Limits(**tomllib.loads(path.read_text(encoding="utf-8"))["giveaway"])


# One world


def labelled(config: SimConfig, seed: int) -> pl.DataFrame:
    """Return the public payments of one world with everything approved, and the kind of each."""
    result = do_nothing(plan_world(build_world(config, seed)), load_economics())
    frauds = result.scorer.frauds().select("payment_id", "kind")
    return result.run.payments.join(
        frauds, on="payment_id", how="left", maintain_order="left"
    ).with_columns(pl.col("kind").fill_null(GENUINE))


def match(world: pl.DataFrame, limits: Limits, seed: int) -> pl.DataFrame:
    """Return each fraud with some genuine payments of about its amount, as `versus` its kind."""
    band = (pl.col("amount_paise").log(2) * limits.bands_per_doubling).floor()
    world = world.with_columns(band.alias("band"))
    fraud = world.filter(pl.col("kind") != GENUINE)
    genuine = world.filter(pl.col("kind") == GENUINE).with_row_index("row")
    rng = np.random.default_rng([limits.sample_seed, seed])
    rows, versus = [], []
    pools = {key[0]: part["row"].to_numpy() for key, part in genuine.group_by("band")}
    for amount_band, kind in fraud.select("band", "kind").iter_rows():
        pool = pools.get(amount_band)
        if pool is not None:
            rows += rng.choice(pool, size=limits.matches).tolist()
            versus += [kind] * limits.matches
    matched = genuine[rows].drop("row").with_columns(pl.Series("versus", versus, dtype=pl.String))
    return pl.concat([fraud.with_columns(versus=pl.col("kind")), matched])


def form(sample: pl.DataFrame, world: pl.DataFrame) -> Floats:
    """Return only the form of each payment: nothing about size, time of day or behaviour."""
    parts: list[Any] = []
    for name in IDS:
        # The order among all IDs of this world, from 0 to 1.
        order = world.select(pl.col(name).unique().sort()).with_row_index("rank")
        place = sample.select(name).join(order, on=name, how="left", maintain_order="left")
        parts.append(place["rank"].to_numpy() / order.height)
        text = np.frombuffer("".join(sample[name]).encode(), dtype=np.uint8)
        parts += list(text.reshape(-1, ID_LENGTH)[:, 4:].T)
    time, amount = sample["time_ms"].to_numpy(), sample["amount_paise"].to_numpy()
    parts += [time % 1_000, time % 100, time % 10, amount % 100]
    parts.append(np.sum([amount % 10**power == 0 for power in range(1, 9)], axis=0))
    parts.append(amount // 100 % 10 == 9)
    return np.column_stack(parts).astype(np.float64)


@dataclass(frozen=True)
class Sample:
    """What the tests need from one world."""

    fields: pl.DataFrame
    kinds: NDArray[np.str_]  # of each payment in `forms`
    versus: NDArray[np.str_]
    forms: Floats


def sample_world(config: SimConfig, seed: int, limits: Limits) -> Sample:
    world = labelled(config, seed)
    chosen = match(world, limits, seed)
    return Sample(
        fields=world.select(*NUMBERS, *CATEGORIES, "kind"),
        kinds=chosen["kind"].to_numpy().astype(str),
        versus=chosen["versus"].to_numpy().astype(str),
        forms=form(chosen, world),
    )


# The two tests


def stronger(auc: float) -> float:
    return max(auc, 1 - auc)


def auc_of(fraud: Floats, genuine: Floats) -> float:
    """Return the chance that a fraud has the higher value. Ties count one half."""
    ordered = np.sort(genuine)
    below = np.searchsorted(ordered, fraud, side="left")
    up_to = np.searchsorted(ordered, fraud, side="right")
    return float((below + up_to).mean() / 2 / len(ordered))


def target_means(samples: Sequence[Sample], name: str, kind: str) -> tuple[Floats, Floats]:
    """Give each value its fraud rate in the OTHER worlds. Return fraud and genuine scores."""
    is_fraud = pl.col("kind") != GENUINE if kind == ALL else pl.col("kind") == kind
    kept = [s.fields.filter(is_fraud | (pl.col("kind") == GENUINE)) for s in samples]
    counts = [
        part.group_by(pl.col(name).cast(pl.String).alias("value")).agg(
            pl.len().alias("n"), is_fraud.sum().cast(pl.Int64).alias("frauds")
        )
        for part in kept
    ]
    fraud, genuine = [], []
    for held_out in range(len(samples)):
        others = pl.concat([part for n, part in enumerate(counts) if n != held_out])
        rates = others.group_by("value").agg(pl.col("frauds").sum() / pl.col("n").sum())
        here = (
            counts[held_out]
            .join(rates.rename({"frauds": "rate"}), on="value", how="left")
            .with_columns(pl.col("rate").fill_null(0.0))
        )
        rate = here["rate"].to_numpy()
        fraud.append(np.repeat(rate, here["frauds"].to_numpy()))
        genuine.append(np.repeat(rate, (here["n"] - here["frauds"]).to_numpy()))
    return np.concatenate(fraud), np.concatenate(genuine)


def field_auc(samples: Sequence[Sample], name: str, kind: str) -> float:
    if name in CATEGORIES:
        return stronger(auc_of(*target_means(samples, name, kind)))
    kinds = np.concatenate([s.fields["kind"].to_numpy() for s in samples])
    values = np.concatenate([s.fields[name].to_numpy() for s in samples]).astype(np.float64)
    chosen = kinds != GENUINE if kind == ALL else kinds == kind
    return stronger(auc_of(values[chosen], values[kinds == GENUINE]))


def format_auc(samples: Sequence[Sample], kind: str, limits: Limits) -> float:
    """Train on all worlds but one, score that one, and judge all of these scores together."""
    keep = [np.ones(len(s.kinds), bool) if kind == ALL else s.versus == kind for s in samples]
    inputs = [s.forms[k] for s, k in zip(samples, keep, strict=True)]
    fraud = [s.kinds[k] != GENUINE for s, k in zip(samples, keep, strict=True)]
    scores = []
    for held_out in range(len(samples)):
        others = [n for n in range(len(samples)) if n != held_out]
        model = HistGradientBoostingClassifier(
            max_iter=limits.trees, early_stopping=False, random_state=limits.sample_seed
        )
        known = np.concatenate([inputs[n] for n in others])
        # One thread for each core is far slower as soon as anything else runs.
        with threadpool_limits(THREADS):
            model.fit(known, np.concatenate([fraud[n] for n in others]))
            scores.append(model.predict_proba(inputs[held_out])[:, 1])
    return float(roc_auc_score(np.concatenate(fraud), np.concatenate(scores)))


# The report


@dataclass(frozen=True)
class Finding:
    test: str
    kind: str
    auc: float
    limit: float

    @property
    def passes(self) -> bool:
        return self.auc <= self.limit


FORM = "IDs, milliseconds and rounding"


def examine(samples: Sequence[Sample], limits: Limits) -> list[Finding]:
    found = sorted({str(kind) for s in samples for kind in s.fields["kind"].unique()} - {GENUINE})
    kinds = [ALL, *found]
    findings = [
        Finding(name, kind, field_auc(samples, name, kind), limits.field_auc_max)
        for name in (*NUMBERS, *CATEGORIES)
        for kind in kinds
    ]
    return findings + [
        Finding(FORM, kind, format_auc(samples, kind, limits), limits.format_auc_max)
        for kind in kinds
    ]


def write_report(
    samples: Sequence[Sample], findings: Sequence[Finding], limits: Limits, seeds: Iterable[int]
) -> str:
    kinds = list(dict.fromkeys(f.kind for f in findings))
    tests = list(dict.fromkeys(f.test for f in findings))
    found = {(f.test, f.kind): f for f in findings}
    counts = pl.concat([s.fields.select("kind") for s in samples])["kind"].value_counts()
    number = dict(counts.iter_rows())
    number[ALL] = sum(count for kind, count in number.items() if kind != GENUINE)

    def cell(test: str, kind: str) -> str:
        one = found[test, kind]
        return f"{one.auc:.3f}" if one.passes else f"**{one.auc:.3f} FAIL**"

    lines = [
        "# Give-away tests (SIM-6)",
        "",
        "Everything is simulated. Development worlds only, with every payment approved. "
        f"Seeds: {', '.join(map(str, seeds))}.",
        "",
        f"0.5 is a coin toss. A single field may reach {limits.field_auc_max:.2f}, and the model "
        f"that sees only form may reach {limits.format_auc_max:.2f}. Categories use the fraud "
        "rate in the other worlds. The model is trained on the other worlds, and compares each "
        "fraud with genuine payments of about the same amount.",
        "",
        f"| AUC | {' | '.join(kinds)} |",
        f"| --- |{' --- |' * len(kinds)}",
        f"| Payments | {' | '.join(f'{number[kind]:,}' for kind in kinds)} |",
        *(f"| {test} | {' | '.join(cell(test, k) for k in kinds)} |" for test in tests),
        "",
        f"Genuine payments: {number[GENUINE]:,}.",
        "",
        "Result: " + ("every test passes." if all(f.passes for f in findings) else "**FAILED.**"),
    ]
    return "\n".join(lines) + "\n"


def run(config: SimConfig, seeds: Sequence[int], limits: Limits, workers: int) -> tuple[str, bool]:
    """Return the report, and whether every test passes."""
    with ProcessPoolExecutor(workers, mp_context=get_context("spawn")) as pool:
        jobs = [pool.submit(sample_world, config, seed, limits) for seed in seeds]
        samples = [job.result() for job in jobs]
    findings = examine(samples, limits)
    return write_report(samples, findings, limits, seeds), all(f.passes for f in findings)


def main(arguments: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=3, help="each needs about 1 GB of memory")
    parser.add_argument("--new-types", action="store_true", help="also look at F7 and F8")
    parser.add_argument("--out", type=Path, default=OUT)
    options = parser.parse_args(arguments)
    config = load_config({"fraud": {"new_types": True}} if options.new_types else None)
    text, passes = run(config, load_seeds().development, load_limits(), options.workers)
    options.out.parent.mkdir(parents=True, exist_ok=True)
    options.out.write_text(text, encoding="utf-8")
    print(text)
    return 0 if passes else 1


if __name__ == "__main__":
    raise SystemExit(main())
