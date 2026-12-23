"""The simulator may not change after the freeze without a dated reason (SIM-5)."""

import datetime
import json
import shutil
from pathlib import Path

import pytest

from experiments.freeze import CHANGES, FROZEN, PARTS, SPEC, fingerprints, freeze, main, unexplained
from tests.commands import REPO

DAY = datetime.date(2026, 12, 23)


@pytest.fixture
def copy(tmp_path: Path) -> Path:
    """A frozen copy of the simulator."""
    for folder in ("sim", "config", "docs"):
        shutil.copytree(REPO / folder, tmp_path / folder)
    (tmp_path / FROZEN).unlink(missing_ok=True)
    (tmp_path / SPEC).write_text("**FROZEN on a day.**\n", encoding="utf-8")
    freeze(tmp_path, DAY)
    return tmp_path


def test_this_repo_is_unchanged_or_explained() -> None:
    if not (REPO / FROZEN).exists():
        # Before the freeze the spec must say so.
        assert "**DRAFT" in (REPO / SPEC).read_text(encoding="utf-8")
        return
    assert "**FROZEN" in (REPO / SPEC).read_text(encoding="utf-8")
    assert unexplained(REPO) == []


@pytest.mark.parametrize(
    ("part", "file"),
    [
        ("spec", SPEC),
        ("settings", "config/sim.toml"),
        ("settings", "config/economics.yaml"),
        ("settings", "config/worlds/tiny.toml"),
        ("code", "sim/fraud.py"),
    ],
)
def test_a_change_needs_a_dated_reason(copy: Path, part: str, file: str) -> None:
    assert unexplained(copy) == []
    with (copy / file).open("a", encoding="utf-8") as text:
        text.write("\n# changed\n")
    assert len(unexplained(copy)) == 1
    assert unexplained(copy)[0].startswith(f"{part} changed")

    digest = fingerprints(copy)[part]
    with (copy / CHANGES).open("a", encoding="utf-8") as text:
        text.write(f"| 2027-01-02 | {part} | `{digest}` |  |\n")
    assert unexplained(copy), "a row without a reason must not count"
    with (copy / CHANGES).open("a", encoding="utf-8") as text:
        text.write(f"| 2027-01-02 | {part} | `{digest}` | A wrong unit. All results rerun |\n")
    assert unexplained(copy) == []


def test_a_new_or_renamed_file_counts(copy: Path) -> None:
    (copy / "sim" / "extra.py").touch()
    assert len(unexplained(copy)) == 1
    (copy / "sim" / "extra.py").unlink()
    (copy / "sim" / "clock.py").rename(copy / "sim" / "watch.py")
    assert len(unexplained(copy)) == 1


def test_an_impossible_date_is_an_error(copy: Path) -> None:
    with (copy / CHANGES).open("a", encoding="utf-8") as text:
        text.write(f"| 2027-13-45 | code | `{'0' * 64}` | Typo |\n")
    with pytest.raises(ValueError, match="month"):
        unexplained(copy)


def test_the_freeze_happens_once(copy: Path) -> None:
    before = (copy / FROZEN).read_bytes()
    assert json.loads(before)["frozen_on"] == "2026-12-23"
    with pytest.raises(SystemExit, match="exists"):
        freeze(copy, DAY)
    assert (copy / FROZEN).read_bytes() == before


def test_a_draft_cannot_be_frozen(copy: Path) -> None:
    (copy / FROZEN).unlink()
    (copy / SPEC).write_text("**DRAFT**", encoding="utf-8")
    with pytest.raises(SystemExit, match="not marked"):
        main(["--freeze"], copy)
    assert not (copy / FROZEN).exists()


def test_the_command_prints_the_hashes(copy: Path, capsys: pytest.CaptureFixture[str]) -> None:
    main([], copy)
    assert set(json.loads(capsys.readouterr().out)) == set(PARTS)
    (copy / FROZEN).unlink()
    main(["--freeze"], copy)
    assert "frozen_on" in capsys.readouterr().out
