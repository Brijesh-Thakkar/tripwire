"""One saved world: the log holds what the bank saw, and the truth stays apart from it."""

import json
from pathlib import Path

import numpy as np
import polars as pl
import pytest

from experiments.worlds import World, only
from tests.experiments.worlds import REGISTRY, hand_rules, small_world


@pytest.fixture(scope="module")
def folder(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return tmp_path_factory.mktemp("world")


@pytest.fixture(scope="module")
def world(folder: Path) -> World:
    return small_world(folder)


def test_the_log_holds_the_exact_values_of_every_decision(folder: Path, world: World) -> None:
    exact = pl.concat([pl.read_parquet(file) for file in sorted(folder.glob("days/*.parquet"))])
    assert world.log.names == REGISTRY.names
    assert exact["payment_id"].to_list() == [name.decode() for name in world.log.ids]
    expected = exact.select(REGISTRY.names).to_numpy().astype(np.float32)
    assert np.array_equal(world.log.values, expected)
    # The rules decided with these values, so scoring the table again gives the same decisions.
    rules = hand_rules()
    scores = rules.scores(world.log.values)
    assert np.array_equal(scores >= rules.tuned.block, (exact["decision"] == "block").to_numpy())


def test_labels_are_late_and_blocked_payments_have_no_report(world: World) -> None:
    log, labels = world.log, world.log.labels
    assert np.all(labels.known_ms >= log.time_ms[labels.row])
    reported = labels.row[~labels.by_analyst]
    assert log.approved[reported].all()
    assert np.all(world.truth.is_fraud[reported])
    assert 0 < labels.by_analyst.sum() < len(labels.row)


def test_the_truth_is_not_in_the_log(folder: Path) -> None:
    names = {file.name for file in (folder / "log").iterdir()}
    assert names == {"payments.parquet", "labels.parquet", "values.npy", "names.txt"}
    for file in (folder / "log").glob("*.parquet"):
        assert not {"kind", "attacker"} & set(pl.read_parquet_schema(file))
    money = json.loads((folder / "truth" / "money.json").read_text(encoding="utf-8"))
    assert money["cost_paise"] == sum(money["costs"].values()) > 0


def test_a_smaller_registry_keeps_what_the_risk_job_needs() -> None:
    small = only(REGISTRY, ["hour"])
    assert set(small.names) == {
        "hour",
        "merchant_count_10m",
        "device_reported_card_share",
        "merchant_fraud_rate",
    }
