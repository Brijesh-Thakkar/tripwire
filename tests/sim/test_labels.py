"""Labels are append-only, and nothing shows a label before it is known (LAB-1, SIM-4)."""

import ast

import pytest
from hypothesis import given
from hypothesis import strategies as st

from sim.labels import Label, LabelHistory
from tests.commands import REPO


def label(known_at: int, name: str = "pay_a") -> Label:
    return Label(name, "fraud", "customer", 0, known_at)


@given(st.lists(st.integers(0, 1_000)), st.integers(-10, 1_010))
def test_no_later_label_is_ever_visible(times: list[int], now: int) -> None:
    history = LabelHistory()
    rows = [label(time, f"pay_{n}") for n, time in enumerate(sorted(times))]
    for row in rows:
        history.append(row)
    assert list(history.known_at(now)) == [row for row in rows if row.label_known_at <= now]


def test_a_correction_adds_a_row() -> None:
    history = LabelHistory()
    history.append(label(5))
    before = history.known_at(5)
    history.append(Label("pay_a", "genuine", "customer", 0, 9))
    assert history.known_at(8) == before
    assert [row.value for row in history.known_at(9)] == ["fraud", "genuine"]


def test_history_cannot_be_rewritten() -> None:
    history = LabelHistory()
    history.append(label(5))
    with pytest.raises(ValueError, match="order"):
        history.append(label(4))
    with pytest.raises(ValueError, match="before its payment"):
        history.append(Label("pay_a", "fraud", "customer", 10, 9))
    rows = history.known_at(5)
    assert isinstance(rows, tuple)
    with pytest.raises(AttributeError):
        rows[0].value = "genuine"  # type: ignore[misc]


def test_known_at_is_the_only_way_to_read_labels() -> None:
    public = {name for name in vars(LabelHistory) if not name.startswith("_")}
    assert public == {"append", "known_at"}
    assert not {"__iter__", "__len__", "__getitem__"} & set(vars(LabelHistory))
    # The private list is not reached from anywhere else, by any spelling.
    for package in ("sim", "engine", "learning", "experiments", "consumers", "api"):
        for file in (REPO / package).rglob("*.py"):
            for node in ast.walk(ast.parse(file.read_text(encoding="utf-8"))):
                if isinstance(node, ast.Attribute) and "__rows" in node.attr:
                    assert file.name == "labels.py", file
