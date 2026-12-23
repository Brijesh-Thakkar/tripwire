"""IDs must look alike and carry no information."""

import re

import numpy as np
from hypothesis import given
from hypothesis import strategies as st

from sim.ids import ALPHABET, ID_LENGTH, Ids, Prefix

prefixes: st.SearchStrategy[Prefix] = st.sampled_from(["pay", "crd", "dev", "mer", "net", "dom"])


@given(st.integers(0, 2**63 - 1), prefixes, st.lists(st.integers(0, 2**40), min_size=1, max_size=4))
def test_every_id_has_one_format(seed: int, prefix: Prefix, number: list[int]) -> None:
    token = Ids(seed).get(prefix, *number)
    assert len(token) == ID_LENGTH
    assert re.fullmatch(rf"{prefix}_[{ALPHABET}]{{16}}", token)
    assert token == Ids(seed).get(prefix, *number)


def test_ids_differ_between_entities_kinds_and_seeds() -> None:
    tokens = [Ids(1).get("crd", n) for n in range(20_000)]
    assert len(set(tokens)) == 20_000
    assert Ids(2).get("crd", 0) != tokens[0]
    assert Ids(1).get("dev", 0)[4:] != tokens[0][4:]
    assert Ids(1).get("pay", 1, 23) != Ids(1).get("pay", 12, 3)


def test_id_order_says_nothing_about_entity_order() -> None:
    """0.035 is five standard errors of a rank correlation for 20,000 pairs."""
    ranks = np.argsort(np.argsort([Ids(1).get("crd", n) for n in range(20_000)]))
    assert abs(np.corrcoef(ranks, np.arange(20_000))[0, 1]) < 0.035


def test_letters_are_evenly_used() -> None:
    """Each letter is expected 10,000 times. Five standard errors are about 500."""
    letters = "".join(Ids(1).get("crd", n)[4:] for n in range(20_000))
    counts = np.array([letters.count(letter) for letter in ALPHABET])
    assert counts.sum() == len(letters)
    assert np.abs(counts - 10_000).max() < 500
