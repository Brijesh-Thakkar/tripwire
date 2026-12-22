"""The pre-commit hook must block a commit when gitleaks finds a secret or is missing.

A fake gitleaks stands in for the real one, which CI's test job does not install.
"""

import shutil
import subprocess
from pathlib import Path

import pytest

from tests.commands import REPO, run, write_script

GITLEAKS = ".tools/bin/gitleaks"


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    (tmp_path / ".githooks").mkdir()
    shutil.copy(REPO / ".githooks/pre-commit", tmp_path / ".githooks")
    run("git", "init", "--quiet", cwd=tmp_path)
    run("git", "config", "core.hooksPath", ".githooks", cwd=tmp_path)
    (tmp_path / "file.txt").write_text("text\n", encoding="utf-8")
    run("git", "add", "file.txt", cwd=tmp_path)
    return tmp_path


def commit(repo: Path) -> subprocess.CompletedProcess[str]:
    return run("git", "commit", "-m", "test", cwd=repo)


def has_commit(repo: Path) -> bool:
    return run("git", "rev-parse", "--verify", "HEAD", cwd=repo).returncode == 0


def test_missing_gitleaks_blocks_the_commit(repo: Path) -> None:
    result = commit(repo)
    assert result.returncode != 0
    assert "make tools" in result.stderr
    assert not has_commit(repo)


def test_a_finding_blocks_the_commit(repo: Path) -> None:
    write_script(repo / GITLEAKS, "exit 1")
    result = commit(repo)
    assert result.returncode != 0
    assert "commit blocked" in result.stderr
    assert not has_commit(repo)


def test_clean_changes_are_committed(repo: Path) -> None:
    write_script(repo / GITLEAKS, 'echo "$@" > args.txt')
    result = commit(repo)
    assert result.returncode == 0, result.stderr
    assert has_commit(repo)
    args = (repo / "args.txt").read_text(encoding="utf-8").split()
    assert {"git", "--staged", "--redact"} <= set(args)
