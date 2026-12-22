"""Competition rows and large files must never be tracked by git (LIC-6).

The rules are in config/repo_files.toml. Only file types that hold data are searched, so code
and documents may name the columns.
"""

import re
import tomllib
from pathlib import Path

import pytest

from tests.commands import REPO, run

CONFIG = tomllib.loads((REPO / "config/repo_files.toml").read_text(encoding="utf-8"))
MAX_BYTES: int = CONFIG["max_bytes"]
FAKE_FILE: str = CONFIG["ieee_cis"]["fake_file"]
COLUMNS: list[str] = CONFIG["ieee_cis"]["columns"]

TEXT_DATA = {".csv", ".tsv", ".json", ".jsonl"}
COLUMN = re.compile(rf"(?<![A-Za-z0-9_])(?:{'|'.join(COLUMNS)})(?![A-Za-z0-9_])".encode())


def tracked_files(root: Path) -> list[str]:
    result = run("git", "ls-files", "-z", cwd=root)
    assert result.returncode == 0, result.stderr
    return [name for name in result.stdout.split("\0") if name]


def problems(root: Path) -> list[str]:
    """Return one message for each tracked file that breaks a rule."""
    found: list[str] = []
    for name in tracked_files(root):
        file = root / name
        # Git stores only the target's name for a link, so never follow one.
        if file.is_symlink() or not file.is_file():
            continue
        size = file.stat().st_size
        if size > MAX_BYTES:
            found.append(f"{name}: {size} bytes, over the limit of {MAX_BYTES}")
        suffix = file.suffix.lower()
        if suffix == ".parquet":
            found.append(f"{name}: Parquet files are not allowed")
        elif suffix in TEXT_DATA and name != FAKE_FILE:
            # Without the zero bytes, UTF-16 text matches too.
            match = COLUMN.search(file.read_bytes().replace(b"\0", b""))
            if match:
                found.append(f"{name}: has the IEEE-CIS column {match[0].decode()}")
    return found


def track(root: Path, name: str, content: bytes) -> None:
    """Add one file to a new git repo in `root`."""
    file = root / name
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_bytes(content)
    for args in (("init", "--quiet"), ("add", "--", name)):
        result = run("git", *args, cwd=root)
        assert result.returncode == 0, result.stderr


def test_this_repo_follows_the_rules() -> None:
    assert "docs/PRD.md" in tracked_files(REPO)
    assert problems(REPO) == []


def test_catches_a_file_over_the_limit(tmp_path: Path) -> None:
    track(tmp_path, "big.bin", b"x" * (MAX_BYTES + 1))
    assert problems(tmp_path) == [f"big.bin: {MAX_BYTES + 1} bytes, over the limit of {MAX_BYTES}"]


def test_passes_a_file_at_the_limit(tmp_path: Path) -> None:
    track(tmp_path, "big.bin", b"x" * MAX_BYTES)
    assert problems(tmp_path) == []


@pytest.mark.parametrize(
    ("name", "content", "column"),
    [
        pytest.param("a.csv", b"TransactionDT,amount\n1,2\n", "TransactionDT", id="csv"),
        pytest.param("a.csv", b'"id","isFraud"\n1,0\n', "isFraud", id="csv-quoted"),
        pytest.param("a.csv", b"# note\nid,id_38\n", "id_38", id="csv-late-header"),
        pytest.param("a.csv", "card1,x\n".encode("utf-16"), "card1", id="csv-utf16"),
        pytest.param("a.tsv", b"id\tcard1\n1\t2\n", "card1", id="tsv"),
        pytest.param("a.json", b'[{"isFraud": 0}]', "isFraud", id="json"),
        pytest.param("a.jsonl", b'{"x": 1}\n{"addr1": 2}\n', "addr1", id="jsonl"),
        pytest.param("deep/er/a.CSV", b"card6\n1\n", "card6", id="folder-and-upper-case"),
        pytest.param(f"copy/{FAKE_FILE}", b"card1\n1\n", "card1", id="fake-file-elsewhere"),
    ],
)
def test_catches_competition_columns(
    tmp_path: Path, name: str, content: bytes, column: str
) -> None:
    track(tmp_path, name, content)
    assert problems(tmp_path) == [f"{name}: has the IEEE-CIS column {column}"]


def test_catches_any_parquet_file(tmp_path: Path) -> None:
    track(tmp_path, "a.parquet", b"PAR1")
    assert problems(tmp_path) == ["a.parquet: Parquet files are not allowed"]


@pytest.mark.parametrize(
    ("name", "content"),
    [
        pytest.param(FAKE_FILE, b"TransactionDT,isFraud,card1\n1,0,2\n", id="fake-file"),
        pytest.param("a.csv", b"card_id,amount_paise\n1,200\n", id="own-columns"),
        pytest.param("a.csv", b"card10,postcard1,card1_hash,isFraudulent\n", id="lookalikes"),
        pytest.param("docs/a.md", b"TransactionDT, isFraud and card1\n", id="document"),
    ],
)
def test_passes_good_files(tmp_path: Path, name: str, content: bytes) -> None:
    track(tmp_path, name, content)
    assert problems(tmp_path) == []


def test_ignores_untracked_files(tmp_path: Path) -> None:
    track(tmp_path, "a.csv", b"amount\n1\n")
    (tmp_path / "local.csv").write_bytes(b"isFraud\n0\n")
    assert problems(tmp_path) == []
