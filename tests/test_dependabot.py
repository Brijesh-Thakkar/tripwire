"""Versions that must move together: Dependabot may not raise one of them alone."""

import re
from typing import Any

import yaml

from tests.commands import REPO

UPDATES: list[dict[str, Any]] = yaml.safe_load(
    (REPO / ".github/dependabot.yml").read_text(encoding="utf-8")
)["updates"]


def ignored(ecosystem: str) -> dict[str, list[str] | None]:
    """Return the ignored names, each with its update types, or None for every update."""
    rules = [rule for u in UPDATES if u["package-ecosystem"] == ecosystem for rule in u["ignore"]]
    return {rule["dependency-name"]: rule.get("update-types") for rule in rules}


def test_node_types_stay_on_the_node_major() -> None:
    assert ignored("npm")["@types/node"] == ["version-update:semver-major"]


def test_uv_image_is_never_raised_alone() -> None:
    assert ignored("docker")["astral-sh/uv"] is None


def test_uv_image_matches_ci() -> None:
    dockerfile = (REPO / "tests/integration/Dockerfile").read_text(encoding="utf-8")
    workflow = (REPO / ".github/workflows/ci.yml").read_text(encoding="utf-8")
    image = re.findall(r"^FROM ghcr\.io/astral-sh/uv:([\d.]+)@", dockerfile, re.MULTILINE)
    in_ci = re.findall(r"uses: astral-sh/setup-uv@.*\n\s+with:\n\s+version: \"([\d.]+)\"", workflow)
    assert in_ci
    assert set(image) == set(in_ci)
