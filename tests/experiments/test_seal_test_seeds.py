"""Always in a temporary folder. No test may touch the real test seeds."""

import hashlib
import re
import stat
import tomllib
from pathlib import Path

import pytest

from experiments.seal_test_seeds import SEALED, main
from tests.commands import REPO, run


def test_it_prints_only_the_hash(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    file = tmp_path / "sealed" / "seeds.toml"
    assert main(["--file", str(file)]) == 0
    assert capsys.readouterr().out == hashlib.sha256(file.read_bytes()).hexdigest() + "\n"
    seeds = tomllib.loads(file.read_text(encoding="utf-8"))["test"]
    assert len(set(seeds)) == 20
    assert all(0 <= seed < 2**63 for seed in seeds)
    assert stat.S_IMODE(file.stat().st_mode) == 0o600


def test_it_refuses_to_overwrite(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    file = tmp_path / "seeds.toml"
    main(["--file", str(file)])
    before = file.read_bytes()
    capsys.readouterr()
    assert main(["--file", str(file)]) == 1
    assert "Refused" in capsys.readouterr().out
    assert file.read_bytes() == before


def test_each_run_draws_other_seeds(tmp_path: Path) -> None:
    for name in ("a", "b"):
        main(["--file", str(tmp_path / name)])
    seeds = [set(tomllib.loads((tmp_path / name).read_text())["test"]) for name in ("a", "b")]
    assert not seeds[0] & seeds[1]


def test_git_ignores_the_real_file() -> None:
    assert SEALED == REPO / ".sealed" / "test-seeds.toml"
    assert run("git", "check-ignore", "--quiet", str(SEALED), cwd=REPO).returncode == 0


def test_the_hash_of_the_real_seeds_is_committed() -> None:
    # Only the form is checked. The seeds stay sealed until the final evaluation.
    text = (REPO / "config" / "test-seeds.sha256").read_text(encoding="utf-8")
    assert re.fullmatch(r"[0-9a-f]{64}\n", text)
