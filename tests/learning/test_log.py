"""The saved log refuses what does not fit together."""

from pathlib import Path

import polars as pl
import pytest

from learning.log import load_log, save_log

PAYMENTS = pl.DataFrame(
    {
        "payment_id": ["a", "b"],
        "time_ms": [1, 2],
        "amount_paise": [100, 200],
        "outcome": ["approve", "block"],
        "settled_ms": [1, 5],
    }
)
LABELS = pl.DataFrame(
    {
        "payment_id": ["a", "a"],
        "value": ["fraud", "genuine"],
        "source": ["customer", "customer"],
        "label_known_at": [10, 20],
    }
)
DAYS = [
    pl.DataFrame({"payment_id": ["a"], "x": [1], "y": [-1.0]}),
    pl.DataFrame({"payment_id": ["b"], "x": [2], "y": [0.5]}),
]


def test_what_is_saved_comes_back(tmp_path: Path) -> None:
    save_log(tmp_path, ["y", "x"], DAYS, PAYMENTS, LABELS)
    log = load_log(tmp_path)
    assert log.values.tolist() == [[-1.0, 1.0], [0.5, 2.0]]
    assert log.columns(["x"]) == [1]
    assert log.approved.tolist() == [True, False]
    assert log.labels.row.tolist() == [0, 0]
    assert log.labels.is_fraud.tolist() == [True, False]
    with pytest.raises(ValueError, match="not in"):
        log.columns(["z"])


def test_mismatches_are_refused(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="same order"):
        save_log(tmp_path, ["x"], DAYS[::-1], PAYMENTS, LABELS)
    with pytest.raises(ValueError, match="features for 1"):
        save_log(tmp_path, ["x"], DAYS[:1], PAYMENTS, LABELS)
    save_log(tmp_path, ["x"], DAYS, PAYMENTS, LABELS.with_columns(payment_id=pl.lit("c")))
    with pytest.raises(ValueError, match="not in the log"):
        load_log(tmp_path)
    save_log(tmp_path, ["x"], DAYS, PAYMENTS, LABELS.reverse())
    with pytest.raises(ValueError, match="order"):
        load_log(tmp_path)
