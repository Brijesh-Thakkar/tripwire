"""The published event schemas match the code, and a breaking change is refused (STR-4)."""

import copy
import json
import shutil
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from engine import schemas
from engine.events import EVENTS
from engine.schemas import FOLDER, breaks, current, problems, publish, revisions


def test_the_published_schemas_match_the_code() -> None:
    assert problems() == []
    assert all(revisions(name) for name in EVENTS)


def change(name: str, edit: Callable[[dict[str, Any]], object]) -> list[str]:
    new = copy.deepcopy(current(name))
    edit(new)
    return breaks(current(name), new)


def test_a_new_field_with_a_default_is_fine() -> None:
    assert change("decision", lambda new: new["properties"].update(more={"type": "string"})) == []
    assert change("decision", lambda new: new.update(description="other words")) == []


def widen(new: dict[str, Any]) -> None:
    new["properties"]["action"]["enum"].append("maybe")


def nested(new: dict[str, Any]) -> None:
    del new["$defs"]["PaidWith"]["properties"]["card_id"]


@pytest.mark.parametrize(
    ("edit", "words"),
    [
        (lambda new: new["properties"].pop("p"), "event.p is gone"),
        (lambda new: new["properties"]["at_ms"].update(type="string"), "event.at_ms changed"),
        (lambda new: new["required"].remove("action"), "no longer always there"),
        (lambda new: new["required"].append("bonus"), "not in old events"),
        (widen, "event.action changed"),
        (nested, "event.payment.card_id is gone"),
        (lambda new: new.update(additionalProperties=False), "event changed"),
    ],
    ids=["removed", "type", "optional", "required", "new-value", "nested", "closed"],
)
def test_refuses_what_breaks_a_reader(edit: Callable[[dict[str, Any]], object], words: str) -> None:
    assert any(words in one for one in change("decision", edit))


def test_an_old_revision_cannot_be_edited_added_or_removed(tmp_path: Path) -> None:
    folder = tmp_path / "schemas"
    shutil.copytree(FOLDER, folder)
    file = revisions("label", folder)[0]
    good = file.read_text()
    file.write_text(good + " ")
    assert any("was changed" in one for one in problems(folder))
    file.unlink()
    assert any("differ" in one for one in problems(folder))
    file.write_text(good)
    assert problems(folder) == []


def test_publishing_adds_a_revision_and_refuses_a_breaking_one(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder = tmp_path / "schemas"
    shutil.copytree(FOLDER, folder)
    assert publish(folder) == []
    real, count = current, len(revisions("label", folder))

    def newer(name: str) -> dict[str, Any]:
        schema = real(name)
        schema["properties"]["more"] = {"type": "string"}
        return schema

    monkeypatch.setattr(schemas, "current", newer)
    assert len(publish(folder)) == len(EVENTS)
    assert len(revisions("label", folder)) == count + 1
    assert problems(folder) == []

    monkeypatch.setattr(schemas, "current", lambda name: {"properties": {}, "type": "object"})
    with pytest.raises(ValueError, match="new topic"):
        publish(folder)
    assert json.loads((folder / "revisions.json").read_text())
