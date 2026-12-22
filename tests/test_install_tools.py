"""scripts/install-tools.sh must refuse any download whose hash is not the pinned one.

Each test runs a copy of the script in a temporary folder, with a fake curl. No network.
"""

import hashlib
import shutil
import subprocess
import tarfile
from pathlib import Path

import pytest

from tests.commands import REPO, run, write_script

VERSION = "1.2.3"


class Workspace:
    """A temporary repo with the script, one fake tool to download and its real hash."""

    def __init__(self, root: Path) -> None:
        self.root = root
        self.installed = root / ".tools/bin/demo"
        (root / "scripts").mkdir()
        (root / "config").mkdir()
        shutil.copy(REPO / "scripts/install-tools.sh", root / "scripts")
        write_script(root / "build/demo", f"echo demo version {VERSION}")
        archive = root / "demo.tar.gz"
        with tarfile.open(archive, "w:gz") as tar:
            tar.add(root / "build/demo", arcname="demo")
        self.sha256 = hashlib.sha256(archive.read_bytes()).hexdigest()
        # Copies the archive to the path after -o, and leaves a mark that it ran.
        write_script(
            root / "fake/curl",
            f'touch "{root}/downloaded"\n'
            f'while [ "$1" != "-o" ]; do shift; done\ncp "{archive}" "$2"',
        )
        self.configure(self.sha256)

    def configure(self, sha256: str) -> None:
        line = f"# comment\ndemo  {VERSION}  {sha256}  https://example.invalid/demo.tar.gz\n"
        (self.root / "config/tools.txt").write_text(line, encoding="utf-8")

    def install(self, *tools: str) -> subprocess.CompletedProcess[str]:
        script = self.root / "scripts/install-tools.sh"
        return run(script, *tools, cwd=self.root, path=self.root / "fake")

    @property
    def downloaded(self) -> bool:
        return (self.root / "downloaded").exists()


@pytest.fixture
def workspace(tmp_path: Path) -> Workspace:
    return Workspace(tmp_path)


def test_installs_a_tool_with_the_right_hash(workspace: Workspace) -> None:
    result = workspace.install("demo")
    assert result.returncode == 0, result.stderr
    assert run(workspace.installed, cwd=workspace.root).stdout == f"demo version {VERSION}\n"


def test_refuses_a_wrong_hash(workspace: Workspace) -> None:
    workspace.configure("0" * 64)
    result = workspace.install("demo")
    assert result.returncode == 1
    assert "SHA-256 mismatch" in result.stderr
    assert not workspace.installed.exists()


def test_wrong_hash_keeps_the_installed_version(workspace: Workspace) -> None:
    write_script(workspace.installed, "echo demo version 1.0.0")
    workspace.configure("0" * 64)
    assert workspace.install("demo").returncode == 1
    assert "1.0.0" in workspace.installed.read_text(encoding="utf-8")


def test_skips_the_right_version(workspace: Workspace) -> None:
    assert workspace.install("demo").returncode == 0
    (workspace.root / "downloaded").unlink()
    result = workspace.install("demo")
    assert result.returncode == 0
    assert "already installed" in result.stdout
    assert not workspace.downloaded


@pytest.mark.parametrize("version", ["1.0.0", "1.2.30"])
def test_replaces_another_version(workspace: Workspace, version: str) -> None:
    write_script(workspace.installed, f"echo demo version {version}")
    assert workspace.install("demo").returncode == 0
    assert f"version {VERSION}\n" in workspace.installed.read_text(encoding="utf-8")


@pytest.mark.parametrize("sha256", ["", "abc", "G" * 64])
def test_refuses_a_missing_or_malformed_hash(workspace: Workspace, sha256: str) -> None:
    workspace.configure(sha256)
    assert workspace.install("demo").returncode == 1
    assert not workspace.downloaded


@pytest.mark.parametrize("tools", [(), ("unknown",)])
def test_refuses_no_tool_or_an_unknown_one(workspace: Workspace, tools: tuple[str, ...]) -> None:
    assert workspace.install(*tools).returncode == 1
    assert not workspace.downloaded
