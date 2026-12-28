"""The bundle that the live engine serves is complete, small, and refused after any change."""

import shutil
from pathlib import Path

import pytest

from engine.decisions.queue import SlotPrice
from engine.features.registry import load_registry
from engine.scoring.bundle import BundleError
from engine.serving import LIVE, load_live

REGISTRY = load_registry()
LIMIT = 5_000_000


@pytest.fixture
def copy(tmp_path: Path) -> Path:
    shutil.copytree(LIVE, tmp_path / "live")
    return tmp_path / "live"


def test_the_committed_bundle_serves_d3() -> None:
    live = load_live(LIVE, REGISTRY)
    settings = live.policy.settings
    assert settings.kind == "D3"
    assert isinstance(settings.slot_price, SlotPrice)
    assert settings.slot_price.slots == settings.economics.reviews_per_day
    assert live.models.main.features == REGISTRY.names
    assert "simulated" in live.models.source["world"]
    assert len(live.rules.tuned.points) == len(live.rules.book.rules)


def test_every_file_is_under_5_mb() -> None:
    sizes = [file.stat().st_size for file in LIVE.rglob("*") if file.is_file()]
    assert sizes
    assert max(sizes) < LIMIT


def test_one_changed_byte_in_any_file_is_refused(copy: Path) -> None:
    names = [file.relative_to(copy) for file in copy.rglob("*") if file.is_file()]
    assert len(names) == 12
    for name in names:
        good = (copy / name).read_bytes()
        changed = bytearray(good)
        changed[len(changed) // 2] ^= 1
        (copy / name).write_bytes(changed)
        with pytest.raises(BundleError):
            load_live(copy, REGISTRY)
        (copy / name).write_bytes(good)
    load_live(copy, REGISTRY)


def test_a_missing_added_or_linked_file_is_refused(copy: Path) -> None:
    (copy / "extra.json").write_text("{}")
    with pytest.raises(BundleError, match="added"):
        load_live(copy, REGISTRY)
    (copy / "extra.json").unlink()
    (copy / "policy.json").rename(copy.parent / "policy.json")
    with pytest.raises(BundleError, match="missing"):
        load_live(copy, REGISTRY)
    (copy / "policy.json").symlink_to(copy.parent / "policy.json")
    with pytest.raises(BundleError, match="not links"):
        load_live(copy, REGISTRY)


def test_a_folder_that_does_not_exist_is_refused(tmp_path: Path) -> None:
    with pytest.raises(BundleError):
        load_live(tmp_path / "nothing", REGISTRY)
