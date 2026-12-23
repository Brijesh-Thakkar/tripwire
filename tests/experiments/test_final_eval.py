"""The whole final evaluation with fake seeds, in a temporary folder, on tiny worlds.

The real one is never run here, and nothing here reads the real seeds.
"""

import datetime
import hashlib
import json
import shutil
from collections.abc import Callable
from pathlib import Path

import pytest

from experiments import eval_freeze, final_eval
from experiments.final_eval import LINE, REAL, RefusedError, main, next_run, rehearsal
from experiments.seal_test_seeds import seal
from tests.commands import REPO
from tests.sim.worlds import small

TODAY = datetime.date(2026, 12, 24)
FAKE_SEEDS = (7_340_213_377_001, 7_340_213_377_002)
CONFIG = small(
    cards=200,
    days=27,
    changes={
        "fraud": {"rate": 0.08, "new_types_from_day": 10},
        "schedule": {"rules_days": 19, "retrain_every_days": 7},
    },
)


def say(answer: str) -> Callable[[str], str]:
    return lambda question: answer


def never(question: str) -> str:
    raise AssertionError("it asked for a reason")


@pytest.fixture(scope="module")
def frozen(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """A frozen copy of this repo, so that a change can be tried on it."""
    root = tmp_path_factory.mktemp("repo")
    skip = shutil.ignore_patterns("__pycache__")
    for name in ("sim", "engine", "learning", "experiments", "config"):
        shutil.copytree(REPO / name, root / name, ignore=skip)
    (root / "docs").mkdir()
    for name in ("simulator-spec.md", "simulator-changes.md"):
        shutil.copy(REPO / "docs" / name, root / "docs" / name)
    shutil.copy(REPO / "uv.lock", root / "uv.lock")
    (root / eval_freeze.FROZEN).unlink(missing_ok=True)
    eval_freeze.freeze(root, TODAY)
    return root


@pytest.fixture(scope="module")
def folder(tmp_path_factory: pytest.TempPathFactory) -> Path:
    where = tmp_path_factory.mktemp("rehearsal")
    text = f"test = [{', '.join(map(str, FAKE_SEEDS))}]\n"
    (where / "test-seeds.toml").write_text(text, encoding="utf-8")
    digest = hashlib.sha256(text.encode()).hexdigest()
    (where / "test-seeds.sha256").write_text(digest + "\n", encoding="utf-8")
    (where / "world.json").write_text(CONFIG.model_dump_json(), encoding="utf-8")
    return where


def test_other_seeds_are_refused(
    frozen: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    seal(tmp_path / "test-seeds.toml")
    (tmp_path / "test-seeds.sha256").write_text("0" * 64 + "\n", encoding="utf-8")
    assert main(["--rehearse", str(tmp_path)], frozen, never) == 1
    assert "REFUSED: the sealed seeds are not the ones" in capsys.readouterr().out
    assert not (tmp_path / "test-set-log.md").exists(), "a refusal is not a look at the worlds"


def test_changed_code_is_refused_until_it_is_explained(
    frozen: Path, folder: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = tmp_path / "repo"
    shutil.copytree(frozen, root)
    with (root / "engine" / "decisions" / "costs.py").open("a", encoding="utf-8") as file:
        file.write("\n# changed\n")
    assert main(["--rehearse", str(folder)], root, never) == 1
    assert "REFUSED: engine changed after the freeze" in capsys.readouterr().out
    digest = eval_freeze.fingerprints(root)["engine"]
    row = f"| 2026-12-24 | engine | `{digest}` | A comment, no result changes |\n"
    (root / eval_freeze.CHANGES).write_text(row, encoding="utf-8")
    assert eval_freeze.unexplained(root) == []
    (root / eval_freeze.FROZEN).unlink()
    assert main(["--rehearse", str(folder)], root, never) == 1
    assert "nothing is frozen yet" in capsys.readouterr().out


def test_the_whole_evaluation_with_fake_seeds(
    frozen: Path, folder: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    places = rehearsal(folder)
    # It is stopped after the first world.
    whole = vars(final_eval)["gates_of"]

    def stop(worlds: object) -> None:
        raise KeyboardInterrupt

    monkeypatch.setattr(final_eval, "gates_of", stop)
    with pytest.raises(KeyboardInterrupt):
        main(["--rehearse", str(folder)], frozen, never)
    assert not places.results.exists()
    monkeypatch.setattr(final_eval, "gates_of", whole)

    # It goes on without a reason, and repeats no world.
    keys = [file.stat().st_mtime_ns for file in sorted(places.out.glob("run-1/*/world.json"))]
    assert main(["--rehearse", str(folder)], frozen, never) == 0
    assert keys == [
        file.stat().st_mtime_ns for file in sorted(places.out.glob("run-1/*/world.json"))
    ]
    lines = LINE.findall(places.log.read_text(encoding="utf-8"))
    assert [(number, event) for _, number, event, _, _ in lines] == [
        ("1", "started"),
        ("1", "finished"),
    ]
    page = places.page.read_text(encoding="utf-8")
    assert page.startswith("# REHEARSAL WITH FAKE SEEDS")
    assert "### G3: " in page and "### G4: " in page and "simulated" in page
    found = json.loads(places.results.read_text(encoding="utf-8"))
    assert [len(rows) for rows in found["gates"].values()] == [8, 4]
    # These worlds are too small to have both of the new types for sure.
    assert {"F7", "F8"} & {
        kind for world in found["worlds"] for kind in world["policies"]["D3"]["by_type"]
    }

    # No seed is anywhere, except in the file that holds them.
    printed = capsys.readouterr().out
    assert "Going on with run 1" in printed and ("G3: " in printed and "G4: " in printed)
    written = [file for file in folder.rglob("*") if file.is_file() and file != places.seeds]
    for seed in map(str, FAKE_SEEDS):
        assert seed not in printed
        assert not [file for file in written if seed.encode() in file.read_bytes()]


def test_another_run_needs_a_typed_reason(tmp_path: Path) -> None:
    log, code = tmp_path / "log.md", "a" * 64
    assert next_run(log, code, never, TODAY) == 1
    assert next_run(log, code, never, TODAY) == 1, "it was stopped, so it goes on"
    with log.open("a", encoding="utf-8") as file:
        file.write(f"| 2026-12-24 | 1 | finished | `{code}` | G3 passed, G4 FAILED |\n")
    before = log.read_text(encoding="utf-8")
    for bad in ("", "   ", "again"):
        with pytest.raises(RefusedError, match="reason"):
            next_run(log, code, say(bad), TODAY)
    assert log.read_text(encoding="utf-8") == before
    reason = "A bug in the scorer | made costs too high"
    assert next_run(log, code, say(reason), TODAY) == 2
    assert LINE.findall(log.read_text(encoding="utf-8"))[-1][4] == reason.replace("|", "/")


def test_new_code_after_a_stopped_run_is_a_new_run(tmp_path: Path) -> None:
    log = tmp_path / "log.md"
    next_run(log, "a" * 64, never, TODAY)
    assert next_run(log, "b" * 64, say("The first run crashed on day 80"), TODAY) == 2


def test_the_real_paths_are_those_of_this_repo() -> None:
    assert REAL.world is None
    assert REAL.seeds == REPO / ".sealed" / "test-seeds.toml"
    assert REAL.page == REPO / "docs" / "results.md"
    assert REAL.results == REPO / "results" / "final.json"


def test_this_repo_is_as_frozen_or_explained() -> None:
    if not (REPO / eval_freeze.FROZEN).exists():
        return  # the development work is not done yet, and final-eval refuses to run
    assert eval_freeze.unexplained(REPO) == []
