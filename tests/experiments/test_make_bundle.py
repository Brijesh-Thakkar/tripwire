"""`make bundle` writes a complete bundle, and replaces an old one only with one that loads."""

from pathlib import Path

import numpy as np

from engine.features.registry import load_registry
from engine.serving import load_live
from experiments.make_bundle import make_bundle
from experiments.worlds import Truth, World
from tests.learning.logs import make_full_log


def test_a_bundle_from_a_small_log_loads(tmp_path: Path) -> None:
    log = make_full_log(8_000)
    rows = len(log.ids)
    world = World(1, log, Truth(np.full(rows, "", dtype=np.str_), np.zeros(rows, dtype=np.int64)))
    folder = tmp_path / "live"
    folder.mkdir()
    (folder / "old.txt").write_text("old")
    sha256 = make_bundle(world, 60, folder)
    live = load_live(folder, load_registry())
    assert live.sha256 == sha256
    assert live.policy.settings.kind == "D3"
    assert not (folder / "old.txt").exists()
    assert [path.name for path in tmp_path.iterdir()] == ["live"]
