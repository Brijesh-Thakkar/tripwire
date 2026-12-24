"""The formulas of section 7, checked against the PRD's own table and by properties."""

import re
from pathlib import Path

import numpy as np
import pytest
from hypothesis import given
from hypothesis import strategies as st

from engine.decisions.costs import block_from, expected_costs, review_between
from engine.economics import load_economics

ECONOMICS = load_economics()
PRD = (Path(__file__).parents[2] / "docs" / "PRD.md").read_text(encoding="utf-8")
ROW = re.compile(r"^\| ₹([\d,]+) \| (0\.\d{3}) \| (0\.\d{3}) and (0\.\d{3}) \|$", re.MULTILINE)
TABLE = [(int(a.replace(",", "")), float(b), float(c), float(d)) for a, b, c, d in ROW.findall(PRD)]
# One cell of the PRD does not follow from its own formula. For 10,000 rupees a review begins at
#   (60 + 0.05 * 350 + 20) / (0.9 * 10,300 + 0.05 * 350 + 20) = 97.5 / 9,307.5 = 0.010475
# which is 0.010. The PRD says 0.011, as if 0.0105 had been rounded again. The formula counts.
# This is the only exception, and the test below fails if the PRD's cell is ever corrected.
PRD_SAYS, FORMULA_SAYS = {(10_000, "low"): 0.011}, {(10_000, "low"): 97.5 / 9_307.5}
CHANCE = st.floats(1e-6, 1 - 1e-6)
AMOUNT = st.integers(1, 100_000_000)


def test_the_table_was_read_from_the_prd() -> None:
    assert [row[0] for row in TABLE] == [100, 500, 2_000, 10_000, 50_000]


@pytest.mark.parametrize(("rupees", "block", "low", "high"), TABLE)
def test_the_cut_offs_of_the_prd(rupees: int, block: float, low: float, high: float) -> None:
    amount = rupees * 100
    assert round(block_from(amount, ECONOMICS), 3) == block
    found_low, found_high = review_between(amount, ECONOMICS)
    assert round(found_high, 3) == high
    if (rupees, "low") in PRD_SAYS:
        assert low == PRD_SAYS[rupees, "low"]
        assert found_low == pytest.approx(FORMULA_SAYS[rupees, "low"], rel=1e-12)
    else:
        assert round(found_low, 3) == low


@pytest.mark.parametrize("rupees", [row[0] for row in TABLE])
def test_the_costs_change_places_exactly_at_the_cut_offs(rupees: int) -> None:
    amount, tiny = rupees * 100, 1e-3
    low, high = review_between(amount, ECONOMICS)
    before, after = (expected_costs(low + d, amount, ECONOMICS) for d in (-tiny, tiny))
    assert before.approve < before.review and after.review < after.approve
    before, after = (expected_costs(high + d, amount, ECONOMICS) for d in (-tiny, tiny))
    assert before.review < before.block and after.block < after.review
    p = block_from(amount, ECONOMICS)
    before, after = (expected_costs(p + d, amount, ECONOMICS) for d in (-tiny, tiny))
    assert before.approve < before.block and after.block < after.approve


def test_costs_worked_out_by_hand() -> None:
    # 1,000 rupees at p = 0.1. Loss 1,300, refusal 170. Review: 60 + 13 + 0.9 * (8.50 + 20).
    costs = expected_costs(0.1, 100_000, ECONOMICS)
    assert costs == (13_000, 15_300, 9_865 - 0)
    # A price of 100 for touching and 40 for the slot.
    dearer = expected_costs(0.1, 100_000, ECONOMICS, touch_price=10_000, slot_price=4_000)
    assert dearer == (13_000, 24_300, 9_865 + 9_000 + 4_000)


@given(CHANCE, CHANCE, AMOUNT)
def test_more_risk_makes_approving_dearer_and_blocking_cheaper(
    one: float, two: float, amount: int
) -> None:
    low, high = sorted((one, two))
    before, after = (expected_costs(p, amount, ECONOMICS) for p in (low, high))
    assert before.approve <= after.approve and before.block >= after.block


@given(CHANCE, AMOUNT, st.integers(0, 10**6), st.integers(0, 10**6))
def test_costs_are_whole_paise_and_prices_only_add(
    p: float, amount: int, touch: int, slot: int
) -> None:
    free = expected_costs(p, amount, ECONOMICS)
    priced = expected_costs(p, amount, ECONOMICS, touch, slot)
    assert all(type(cost) is int and cost >= 0 for cost in (*free, *priced))
    assert priced.approve == free.approve
    assert priced.block >= free.block and priced.review >= free.review


@given(st.lists(st.tuples(CHANCE, AMOUNT), min_size=1, max_size=20), st.integers(0, 10**6))
def test_one_payment_and_a_table_agree(rows: list[tuple[float, int]], price: int) -> None:
    p, amount = np.array([row[0] for row in rows]), np.array([row[1] for row in rows])
    table = expected_costs(p, amount, ECONOMICS, price, price)
    for place, (chance, paise) in enumerate(rows):
        one = expected_costs(chance, paise, ECONOMICS, price, price)
        assert one == tuple(int(column[place]) for column in table)
