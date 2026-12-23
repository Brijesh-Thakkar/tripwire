"""The comparison pairs world with world, and its interval comes from whole worlds."""

from typing import Any

import pytest

from experiments.money_tables import (
    Tables,
    pooled_false_alarms,
    resampled,
    rescored,
    saving,
    signed,
)
from sim.economics import load_economics

PRICES = load_economics()


def world(name: str, **costs: int) -> dict[str, Any]:
    return {
        "world": name,
        "policies": {
            policy: {"cost_paise": cost, "touched": 5, "genuine": {"count": 1_000}}
            for policy, cost in costs.items()
        },
    }


def test_savings_by_hand() -> None:
    worlds = [world("a", D0=1_000, D3=900), world("b", D0=3_000, D3=2_500)]
    found = saving(worlds, "D3", "D0", 0.95)
    assert found.each == (100, 500)
    assert found.paise.mean == 300 and found.share.mean == pytest.approx(600 / 4_000)
    # With two worlds the extremes are twice the one world and twice the other.
    assert (found.paise.low, found.paise.high) == (100, 500)
    assert found.paise.excludes_zero
    assert pooled_false_alarms(worlds, "D3") == 0.005


def test_a_tie_does_not_exclude_zero() -> None:
    worlds = [world(str(n), D1=1_000, D3=1_000 + (-1) ** n * 50) for n in range(20)]
    found = saving(worlds, "D3", "D1", 0.95)
    assert found.paise.low < 0 < found.paise.high and not found.paise.excludes_zero


def test_the_same_worlds_always_give_the_same_interval() -> None:
    assert resampled(20, lambda picks: picks.mean(axis=1), 0.95) == resampled(
        20, lambda picks: picks.mean(axis=1), 0.95
    )


def test_a_run_can_be_priced_again() -> None:
    found = {
        "fraud_approved_paise": 1_000_000,
        "fraud_approved": 4,
        "costs": {
            "fraud_losses": 1_000_000,
            "claims": 120_000,
            "lost_income": 2_000,
            "annoyance": 45_000,
            "reviews": 6_000,
            "waiting": 2_000,
        },
    }
    assert rescored(found, PRICES, PRICES) == sum(found["costs"].values())  # type: ignore[attr-defined]
    changes = {"loss_share": 0.5, "annoyance_paise": 100_000, "lost_income_share": 0.05}
    other = PRICES.model_copy(update=changes)
    # Half the loss, three refusals at 1,000 rupees, and lost income times 2.5.
    assert rescored(found, PRICES, other) == 500_000 + 120_000 + 5_000 + 300_000 + 8_000


def test_signs_and_labels() -> None:
    assert signed(-12_345) == "-₹123.45" and signed(100.4) == "+₹1.00"
    table = Tables([world("a", D0=1)], "*Simulated.*", 0.95).table(["A"], [["1"]])
    assert table[0] == "*Simulated.*"
