"""What the bank recorded about its own decisions: the only thing that a model may learn from.

One folder holds one world: the feature values that each decision saw (FEAT-5), what happened to
the payment, and the labels with the time at which each was learned (LAB-1). The truth is not in
it and has no place in it. Times are milliseconds since the first day began.
"""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
import polars as pl
from numpy.typing import NDArray

DAY = 86_400_000
Floats = NDArray[np.floating[Any]]
Ints = NDArray[np.int64]
Bools = NDArray[np.bool_]

PAYMENTS = {
    "payment_id": pl.String(),
    "time_ms": pl.Int64(),
    "amount_paise": pl.Int64(),
    "outcome": pl.Enum(["approve", "block"]),
    "settled_ms": pl.Int64(),
}
LABELS = {
    "payment_id": pl.String(),
    "value": pl.Enum(["genuine", "fraud"]),
    "source": pl.Enum(["customer", "analyst"]),
    "label_known_at": pl.Int64(),
}


@dataclass(frozen=True)
class Labels:
    """The label history, oldest news first. `row` is the place of the payment in the log."""

    row: Ints
    is_fraud: Bools
    by_analyst: Bools
    known_ms: Ints


@dataclass(frozen=True)
class Log:
    names: tuple[str, ...]  # of the columns of `values`
    values: Floats  # one row for each payment, in order of time
    ids: NDArray[np.bytes_]
    time_ms: Ints
    amount_paise: Ints
    approved: Bools
    settled_ms: Ints  # when the bank knew whether it approved
    labels: Labels
    # EXP-1: the chance with which exploration let a would-be block through. NaN for all others.
    chance: Floats | None = None

    def weights(self, row: Ints) -> Floats | None:
        """Return 1 / chance for what exploration approved and 1 for the rest, or None if all are 1.

        One payment that went through stands for all the would-be blocks like it (EXP-5).
        """
        if self.chance is None:
            return None
        chance = self.chance[row]
        explored = ~np.isnan(chance) & self.approved[row]
        return np.where(explored, 1 / chance, 1.0) if explored.any() else None

    def columns(self, names: Sequence[str]) -> list[int]:
        """Return the places of these features. An unknown name is an error."""
        return [self.names.index(name) for name in names]


def save_log(
    folder: Path,
    names: Sequence[str],
    days: Iterable[pl.DataFrame],
    payments: pl.DataFrame,
    labels: pl.DataFrame,
) -> None:
    """Write one world. `days` holds the feature values, in the same order as the payments."""
    folder.mkdir(parents=True, exist_ok=True)
    payments.select(pl.col(name).cast(kind) for name, kind in PAYMENTS.items()).write_parquet(
        folder / "payments.parquet"
    )
    labels.select(pl.col(name).cast(kind) for name, kind in LABELS.items()).write_parquet(
        folder / "labels.parquet"
    )
    (folder / "names.txt").write_text("\n".join(names), encoding="utf-8")
    # One day after another, because a whole world of exact values would fill the memory.
    table = np.lib.format.open_memmap(
        folder / "values.npy", mode="w+", dtype=np.float32, shape=(payments.height, len(names))
    )
    start = 0
    for day in days:
        ids = payments["payment_id"].slice(start, day.height)
        if not day["payment_id"].equals(ids):
            raise ValueError("the features and the payments are not in the same order")
        table[start : start + day.height] = day.select(names).to_numpy()
        start += day.height
    if start != payments.height:
        raise ValueError(f"{payments.height} payments, but features for {start}")
    table.flush()


def load_log(folder: Path) -> Log:
    payments = pl.read_parquet(folder / "payments.parquet")
    labels = pl.read_parquet(folder / "labels.parquet")
    places = payments.select("payment_id").with_row_index("row")
    labels = labels.join(places, on="payment_id", how="left", maintain_order="left")
    if labels["row"].null_count():
        raise ValueError("a label belongs to a payment that is not in the log")
    known = labels["label_known_at"].to_numpy()
    if np.any(np.diff(known) < 0):
        raise ValueError("labels must be in the order in which they were learned")
    return Log(
        names=tuple((folder / "names.txt").read_text(encoding="utf-8").split("\n")),
        values=np.load(folder / "values.npy", mmap_mode="r"),
        ids=payments["payment_id"].to_numpy().astype(np.bytes_),
        time_ms=payments["time_ms"].to_numpy(),
        amount_paise=payments["amount_paise"].to_numpy(),
        approved=(payments["outcome"] == "approve").to_numpy(),
        settled_ms=payments["settled_ms"].to_numpy(),
        labels=Labels(
            row=labels["row"].to_numpy().astype(np.int64),
            is_fraud=(labels["value"] == "fraud").to_numpy(),
            by_analyst=(labels["source"] == "analyst").to_numpy(),
            known_ms=known,
        ),
    )
