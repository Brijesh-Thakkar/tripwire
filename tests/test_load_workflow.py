"""The published load test runs only by hand, with no secrets and no right to change anything."""

from typing import Any

import yaml

from tests.commands import REPO

TEXT = (REPO / ".github/workflows/load.yml").read_text(encoding="utf-8")
WORKFLOW: dict[Any, Any] = yaml.safe_load(TEXT)


def test_it_starts_only_by_hand() -> None:
    assert WORKFLOW[True] == {"workflow_dispatch": None}  # YAML 1.1 reads `on` as true


def test_it_may_only_read() -> None:
    assert WORKFLOW["permissions"] == {}
    assert [job["permissions"] for job in WORKFLOW["jobs"].values()] == [{"contents": "read"}]
    assert "secrets." not in TEXT


def test_it_uses_the_standard_runner_and_uploads_even_after_a_failure() -> None:
    [job] = WORKFLOW["jobs"].values()
    assert job["runs-on"] == "ubuntu-26.04"
    [upload] = [s for s in job["steps"] if "upload-artifact" in s.get("uses", "")]
    assert upload["if"] == "${{ always() }}"
