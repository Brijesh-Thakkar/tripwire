"""Streams must repeat exactly and must not touch each other."""

import ast

import numpy as np
from hypothesis import given
from hypothesis import strategies as st

from sim.streams import Kind, Streams, digest
from tests.commands import REPO

seeds = st.integers(0, 2**63 - 1)
kinds: st.SearchStrategy[Kind] = st.sampled_from(["world", "card", "merchant", "hostel"])
numbers = st.integers(0, 2**40)
purposes = st.text(max_size=20)
names = st.tuples(seeds, kinds, numbers, purposes)


def draw(seed: int, kind: Kind, number: int, purpose: str) -> bytes:
    return Streams(seed).get(kind, number, purpose).bytes(32)


@given(names)
def test_the_same_name_gives_the_same_numbers(name: tuple[int, Kind, int, str]) -> None:
    assert draw(*name) == draw(*name)


@given(names, names)
def test_different_names_give_different_numbers(
    first: tuple[int, Kind, int, str], second: tuple[int, Kind, int, str]
) -> None:
    assert (draw(*first) == draw(*second)) == (first == second)


@given(seeds, numbers, st.lists(purposes, max_size=5))
def test_a_new_purpose_leaves_existing_streams_alone(
    seed: int, number: int, added: list[str]
) -> None:
    alone = Streams(seed).get("card", number, "amounts").random(8)
    streams = Streams(seed)
    existing = streams.get("card", number, "amounts")
    first = existing.random(4)
    for purpose in added:
        streams.get("card", number, purpose).random(100)
    assert np.array_equal(np.concatenate([first, existing.random(4)]), alone)


part = st.one_of(st.integers(), st.text(max_size=5))


@given(st.lists(part, max_size=4), st.lists(part, max_size=4))
def test_digest_never_mixes_up_its_parts(first: list[str | int], second: list[str | int]) -> None:
    assert (digest(16, *first) == digest(16, *second)) == (first == second)


def test_streams_look_independent() -> None:
    """Neighbouring cards must not move together. 0.08 is five standard errors for 4,000 draws."""
    streams = Streams(1)
    draws = np.array([streams.get("card", n, "x").random(4_000) for n in range(12)])
    correlations = np.corrcoef(draws) - np.eye(12)
    assert np.abs(correlations).max() < 0.08


def test_the_numbers_have_not_changed() -> None:
    """A new NumPy may change its methods. Then every world changes, so this must be noticed."""
    rng = Streams(1001).get("card", 7, "example")
    assert rng.integers(0, 1_000, 5).tolist() == EXPECTED_INTEGERS
    assert rng.poisson(3.0, 5).tolist() == EXPECTED_POISSON
    assert np.rint(rng.normal(0, 1_000, 3)).tolist() == EXPECTED_NORMAL


EXPECTED_INTEGERS = [767, 264, 669, 737, 585]
EXPECTED_POISSON = [2, 1, 3, 1, 6]
EXPECTED_NORMAL = [-429.0, -1649.0, 608.0]


def test_only_streams_py_makes_random_numbers() -> None:
    """No global random state and no hash(), whose values for text change between runs."""
    for file in sorted((REPO / "sim").glob("*.py")):
        tree = ast.parse(file.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import | ast.ImportFrom):
                module = node.module if isinstance(node, ast.ImportFrom) else node.names[0].name
                assert module not in ("random", "secrets", "uuid"), file.name
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
                assert node.func.id != "hash", file.name
            if isinstance(node, ast.Attribute) and node.attr == "random" and file.stem != "streams":
                assert ast.unparse(node.value) != "np", file.name
