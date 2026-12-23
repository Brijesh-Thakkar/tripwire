"""The shuffled-links test (ML-5): the same payments, but with who shares what made random.

Each card keeps its number of devices and addresses, and each device and address keeps its number
of cards. Only which card goes with which is drawn anew. The link features are then computed again
from the first payment on, by the same store and the same job. If a model does as well with these,
the real links taught it nothing.

What cannot change by this: how many devices or merchants one card has. These counts are link
features too, but they describe the card alone. Merchants are not rewired for the same reason: no
feature asks which cards a merchant shares.
"""

from collections.abc import Iterator
from pathlib import Path

import numpy as np
import polars as pl

from engine.features.registry import Registry
from experiments.bridge import first_day_ms
from experiments.closed_loop import FeaturePolicy
from experiments.worlds import only
from learning.log import DAY, Floats, Ints
from sim.clock import HOUR
from sim.config import SimConfig
from sim.labels import Label
from sim.records import PublicPayment

ROUNDS = 1_000


def rewire(card: Ints, other: Ints, rng: np.random.Generator) -> Ints:
    """Return a new partner for each link. No card gets the same partner twice."""
    new = rng.permutation(other)
    width = int(other.max()) + 1
    for _ in range(ROUNDS):
        pair = card * width + new
        order = np.argsort(pair, kind="stable")
        twice = order[1:][pair[order][1:] == pair[order][:-1]]
        if not len(twice):
            return new
        for one, two in zip(twice, rng.integers(len(new), size=len(twice)), strict=True):
            new[one], new[two] = new[two], new[one]
    raise RuntimeError("these links leave no room to rewire them")


def rewire_payments(payments: pl.DataFrame, seed: int) -> pl.DataFrame:
    """Rewire cards with devices, and cards with addresses."""
    for number, name in enumerate(("device_id", "address_id")):
        links = payments.select("card_id", name).unique().sort("card_id", name)
        card = links["card_id"].rank("dense").to_numpy().astype(np.int64)
        names = links[name].unique().sort()
        place = links[name].rank("dense").to_numpy().astype(np.int64) - 1
        new = rewire(card, place, np.random.default_rng([seed, number]))
        links = links.with_columns(names.gather(new).alias("new"))
        payments = (
            payments.join(links, on=["card_id", name], how="left", maintain_order="left")
            .with_columns(pl.col("new").alias(name))
            .drop("new")
        )
    return payments


def link_names(registry: Registry) -> tuple[str, ...]:
    return tuple(feature.name for feature in registry.features if "links" in feature.needs)


def replay_links(
    payments: pl.DataFrame,
    labels: list[Label],
    config: SimConfig,
    registry: Registry,
    folder: Path,
) -> Floats:
    """Compute the link features of finished payments again. Nobody reacts to anything."""
    small = only(registry, link_names(registry))
    policy = FeaturePolicy(small, first_day_ms(config), folder)
    known = tuple(labels)
    times = np.array([label.label_known_at for label in labels], dtype=np.int64)
    fields = list(PublicPayment._fields)
    days = (
        payments.filter(pl.col("time_ms") // DAY == day).select(fields)
        for day in range(config.world.days)
    )
    hour = 0

    def hours_until(time_ms: int) -> Iterator[int]:
        nonlocal hour
        while hour * HOUR <= time_ms:
            yield hour * HOUR
            hour += 1

    for day in days:
        for row in day.iter_rows():
            payment = PublicPayment(*row)
            for now in hours_until(payment.time_ms):
                arrived = int(np.searchsorted(times, now, side="right"))
                policy.new_minute(now, lambda arrived=arrived: known[:arrived])  # type: ignore[misc]
            policy.decide(payment)
    policy.save()
    files = sorted(folder.glob("day-*.parquet"))
    names = link_names(registry)
    parts = [pl.read_parquet(file).select(names).to_numpy().astype(np.float32) for file in files]
    result: Floats = np.concatenate(parts)
    return result


def rewire_world(
    world: Path, config: SimConfig, registry: Registry, seed: int, folder: Path
) -> None:
    """Write the link features of one saved world with rewired links."""
    payments = rewire_payments(pl.read_parquet(world / "public.parquet"), seed)
    rows = pl.read_parquet(world / "log" / "labels.parquet")
    labels = [Label(*row) for row in with_payment_time(rows, payments).iter_rows()]
    values = replay_links(payments, labels, config, registry, folder / "days")
    np.save(folder / "links.npy", values)


def with_payment_time(labels: pl.DataFrame, payments: pl.DataFrame) -> pl.DataFrame:
    """Return the labels with the fields of the simulator, in its order."""
    times = payments.select("payment_id", pl.col("time_ms").alias("happened_ms"))
    return (
        labels.join(times, on="payment_id", how="left", maintain_order="left")
        .select(Label._fields)
        .with_columns(pl.col("value", "source").cast(pl.String))
    )
