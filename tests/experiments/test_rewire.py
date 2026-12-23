"""Rewiring keeps every count and changes only who shares what. The replay repeats the real run."""

from pathlib import Path

import numpy as np
import polars as pl
import pytest

from experiments.rewire import link_names, replay_links, rewire, rewire_payments, with_payment_time
from sim.labels import Label
from tests.experiments.worlds import REGISTRY, small_config, small_world


@pytest.fixture(scope="module")
def folder(tmp_path_factory: pytest.TempPathFactory) -> Path:
    path = tmp_path_factory.mktemp("world")
    small_world(path, days=25)
    return path


def links(payments: pl.DataFrame, name: str) -> pl.DataFrame:
    return payments.select("card_id", name).unique().sort("card_id", name)


def test_every_count_stays_and_the_partners_change(folder: Path) -> None:
    before = pl.read_parquet(folder / "public.parquet")
    after = rewire_payments(before, seed=5)
    assert after.equals(rewire_payments(before, seed=5))
    assert after.drop("device_id", "address_id").equals(before.drop("device_id", "address_id"))
    for name in ("device_id", "address_id"):
        old, new = links(before, name), links(after, name)
        assert old.height == new.height
        for side in ("card_id", name):
            assert old[side].value_counts().sort(side).equals(new[side].value_counts().sort(side))
        same = old.join(new, on=["card_id", name]).height
        assert same < 0.2 * old.height


def test_links_that_cannot_be_rewired_are_an_error() -> None:
    card = np.array([0, 0])
    with pytest.raises(RuntimeError, match="no room"):
        rewire(card, np.array([3, 3]), np.random.default_rng(0))


def test_the_replay_gives_the_link_features_of_the_real_run(folder: Path, tmp_path: Path) -> None:
    config = small_config(days=25)
    payments = pl.read_parquet(folder / "public.parquet")
    rows = with_payment_time(pl.read_parquet(folder / "log" / "labels.parquet"), payments)
    labels = [Label(*row) for row in rows.iter_rows()]
    names = list(REGISTRY.names)
    places = [names.index(name) for name in link_names(REGISTRY)]
    real = np.load(folder / "log" / "values.npy")[:, places]
    assert np.array_equal(replay_links(payments, labels, config, REGISTRY, tmp_path / "a"), real)

    other = replay_links(rewire_payments(payments, 5), labels, config, REGISTRY, tmp_path / "b")
    changed = {
        name: np.mean(other[:, n] != real[:, n]) for n, name in enumerate(link_names(REGISTRY))
    }
    assert changed["device_cards_7d"] > 0.05
    # What describes the card alone cannot change.
    assert changed["card_merchants_7d"] == changed["card_devices_7d"] == 0
