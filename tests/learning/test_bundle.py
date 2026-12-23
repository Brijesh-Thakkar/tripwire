"""A bundle comes back exactly, and any change to it is refused (REL-5)."""

import hashlib
import json
import shutil
from pathlib import Path

import numpy as np
import pytest

from engine.features.registry import Feature, Registry
from engine.scoring.bundle import BundleError, load_bundle
from engine.scoring.model import Model
from learning.bundle import save_bundle
from learning.log import DAY
from learning.recipes import Recipe, TreeParams, every_feature, request_only
from learning.settings import load_settings
from learning.train import train
from tests.learning.logs import REGISTRY, make_full_log

LOG = make_full_log(8_000)
SETTINGS = load_settings()


def fit(features: tuple[str, ...]) -> Model:
    params = TreeParams(
        sample_rate=0.1,
        count=10,
        depth=3,
        rate=0.3,
        min_child_weight=1.0,
        rows=1.0,
        columns=1.0,
        l2=1.0,
    )
    recipe = Recipe(features=features, method="L2", params=params)
    return train(LOG, recipe, 60 * DAY, REGISTRY, SETTINGS).finished("beta")


MAIN, BACKUP = fit(every_feature(REGISTRY)), fit(request_only(REGISTRY))


@pytest.fixture
def folder(tmp_path: Path) -> Path:
    path = tmp_path / "bundle"
    save_bundle(path, MAIN, BACKUP, {"commit": "abc"}, {"average_precision": 0.5}, REGISTRY)
    return path


def test_a_bundle_gives_the_same_scores_after_loading(folder: Path) -> None:
    bundle = load_bundle(folder, REGISTRY)
    values = LOG.values[:500]
    assert np.array_equal(bundle.main.probability(values), MAIN.probability(values))
    own = values[:, LOG.columns(BACKUP.features)]
    assert np.array_equal(bundle.backup.probability(own), BACKUP.probability(own))
    assert bundle.source["commit"] == "abc"
    assert load_bundle(folder, REGISTRY, bundle.sha256).sha256 == bundle.sha256
    with pytest.raises(BundleError, match="not the bundle"):
        load_bundle(folder, REGISTRY, "0" * 64)


def files(folder: Path) -> list[str]:
    found = (file for file in folder.rglob("*") if file.is_file())
    return sorted(file.relative_to(folder).as_posix() for file in found)


def test_nothing_in_a_bundle_can_run_code(folder: Path) -> None:
    assert {Path(name).suffix for name in files(folder)} == {".json", ".ubj"}


def test_one_changed_byte_in_any_file_is_refused(folder: Path) -> None:
    for name in files(folder):
        path = folder / name
        good = path.read_bytes()
        changed = bytearray(good)
        changed[len(changed) // 2] ^= 1
        path.write_bytes(changed)
        with pytest.raises(BundleError):
            load_bundle(folder, REGISTRY)
        path.write_bytes(good)
    load_bundle(folder, REGISTRY)


def test_a_missing_or_added_file_is_refused(folder: Path) -> None:
    for name in files(folder):
        path = folder / name
        good = path.read_bytes()
        path.unlink()
        with pytest.raises(BundleError):
            load_bundle(folder, REGISTRY)
        path.write_bytes(good)
    (folder / "main" / "extra.json").write_text("{}")
    with pytest.raises(BundleError, match="added"):
        load_bundle(folder, REGISTRY)


def test_a_link_is_refused(folder: Path, tmp_path: Path) -> None:
    shutil.move(folder / "metrics.json", tmp_path / "metrics.json")
    (folder / "metrics.json").symlink_to(tmp_path / "metrics.json")
    with pytest.raises(BundleError, match="not links"):
        load_bundle(folder, REGISTRY)


def changed_registry(name: str, **changes: object) -> Registry:
    features = tuple(
        feature.model_copy(update=changes) if feature.name == name else feature
        for feature in REGISTRY.features
    )
    return with_features(features)


def with_features(features: tuple[Feature, ...]) -> Registry:
    # A copy would keep the names that the old registry has already worked out.
    return Registry(settings=REGISTRY.settings, features=features)


def test_other_features_are_refused(folder: Path) -> None:
    fewer = with_features(REGISTRY.features[1:])
    with pytest.raises(BundleError, match="other features"):
        load_bundle(folder, fewer)
    swapped = (REGISTRY.features[1], REGISTRY.features[0], *REGISTRY.features[2:])
    with pytest.raises(BundleError, match="other features"):
        load_bundle(folder, with_features(swapped))
    with pytest.raises(BundleError, match="in another way"):
        load_bundle(folder, changed_registry("card_count_7d", window=DAY))
    # New words for people do not matter to the model.
    load_bundle(folder, changed_registry("card_count_7d", reason="{value} in a week"))


def rewrite(folder: Path, name: str, **changes: object) -> None:
    """Change a file and its hash, as a mistake in the training code would."""
    path = folder / name
    path.write_text(json.dumps(json.loads(path.read_text()) | changes))
    manifest = json.loads((folder / "manifest.json").read_text())
    manifest["files"][name] = hashlib.sha256(path.read_bytes()).hexdigest()
    (folder / "manifest.json").write_text(json.dumps(manifest))


def test_a_bundle_that_makes_no_sense_is_refused(folder: Path) -> None:
    rewrite(folder, "main/calibration.json", fraud=-1.0)
    with pytest.raises(BundleError):
        load_bundle(folder, REGISTRY)


def test_a_backup_that_needs_live_windows_is_refused(tmp_path: Path) -> None:
    save_bundle(tmp_path / "bad", MAIN, MAIN, {}, {}, REGISTRY)
    with pytest.raises(BundleError, match="no backup"):
        load_bundle(tmp_path / "bad", REGISTRY)
