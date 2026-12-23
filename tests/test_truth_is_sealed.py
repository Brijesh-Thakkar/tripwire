"""Only the scorer may open the truth, and only a few modules may open the scorer (SIM-4)."""

from pathlib import Path

import pytest

from tests.test_import_rules import REPO, imports, module_name

# Reports, the give-away tests and world runs. engine/ and learning/ cannot reach any of them.
SCORER_USERS = {"sim.report"}


def importers(root: Path, target: str) -> set[str]:
    """Return every module outside tests/ that imports the target, in any way."""
    folders = ("sim", "engine", "api", "consumers", "learning", "experiments", "ieee", "scripts")
    return {
        module_name(root, file)
        for folder in folders
        for file in (root / folder).rglob("*.py")
        if any(name == target or name.startswith(f"{target}.") for name in imports(root, file))
    }


def test_only_the_scorer_opens_the_truth() -> None:
    assert importers(REPO, "sim.truth") == {"sim.scorer"}


def test_few_modules_open_the_scorer() -> None:
    users = importers(REPO, "sim.scorer")
    assert {name for name in users if not name.startswith("experiments.")} <= SCORER_USERS


@pytest.mark.parametrize(
    "source",
    [
        "import sim.truth",
        "from sim import truth",
        "from sim.truth import TruthStore",
        "from .truth import TruthStore",
        'import importlib\nimportlib.import_module("sim.truth")',
        "def f():\n    from sim import truth as t",
    ],
)
def test_catches_each_import_form(tmp_path: Path, source: str) -> None:
    (tmp_path / "sim").mkdir()
    (tmp_path / "sim" / "other.py").write_text(source, encoding="utf-8")
    assert importers(tmp_path, "sim.truth") == {"sim.other"}
