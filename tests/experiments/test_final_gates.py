"""Gates G3 and G4: each condition by hand, at its limit, and a fail that nobody can overlook."""

from typing import Any

import pytest

from experiments.final_results import gate_lines, load_money_gates, model_gate, money_gate
from experiments.measure import load_model_gates
from experiments.money_tables import Tables


def explored(let: float, through: int) -> dict[str, Any]:
    """1,000 covered blocks of which 600 are fraud. The first ones went through."""
    names = ("card", "p", "chance", "through", "frauds", "is_fraud")
    rows = [(n, 0.6, 0.1, n < through, let, n % 10 < 6) for n in range(1_000)]
    return {"blocks": dict(zip(names, map(list, zip(*rows, strict=True)), strict=True))}


def world(
    *, d3: int = 80, m3: float = 0.8, touched: int = 5, let: float = 0.6, loss: int = 100
) -> dict[str, Any]:
    costs = {"nothing": 200, "D0": 100, "D1": 90, "D2": 85, "D3": d3, "oracle": 1}
    policies = {
        name: {"cost_paise": cost * 1_000, "touched": touched, "genuine": {"count": 1_000}}
        for name, cost in costs.items()
    }
    return {
        "world": "1",
        "policies": policies,
        "models": {
            "M0": {"average_precision": 0.5},
            "M1": {"average_precision": 0.6},
            "M3": {"average_precision": m3, "bands": [[loss, 100]] * 5},
        },
        "exploration": explored(let, through=100),
    }


def passed(rows: list[dict[str, Any]]) -> list[bool]:
    return [one["passed"] for one in rows]


def test_the_limits_are_those_of_the_prd() -> None:
    models, limits = load_model_gates(), load_money_gates()
    assert (models.confidence, models.loss_error_max, models.band_loss_error_max) == (
        0.95,
        0.10,
        0.25,
    )
    assert (limits.false_alarm_max, limits.exploration_error_max) == (0.0055, 0.05)


def test_a_good_result_passes_both() -> None:
    worlds = [world(d3=80 + n % 3, m3=0.8 + n / 1_000) for n in range(20)]
    assert passed(model_gate(worlds)) == [True] * 8
    assert passed(money_gate(worlds)) == [True] * 4


@pytest.mark.parametrize(
    ("change", "failing"),
    [({"d3": 95}, [1]), ({"d3": 120}, [0, 1]), ({"touched": 6}, [2]), ({"let": 0.66}, [3])],
)
def test_each_money_condition_can_fail(change: dict[str, Any], failing: list[int]) -> None:
    rows = passed(money_gate([world(**change)] * 20))
    assert [number for number, one in enumerate(rows) if not one] == failing


@pytest.mark.parametrize(
    ("change", "failing"),
    [
        ({"m3": 0.55}, [1]),
        ({"loss": 111}, [2]),
        ({"loss": 70}, [2, 3, 4, 5, 6, 7]),
    ],
)
def test_each_model_condition_can_fail(change: dict[str, Any], failing: list[int]) -> None:
    worlds = [world(**({"m3": 0.8} | change)) for _ in range(20)]
    rows = passed(model_gate(worlds))
    assert [number for number, one in enumerate(rows) if not one] == failing


def test_a_lead_that_could_be_luck_fails() -> None:
    worlds = [world(d3=60 if n % 2 else 118) for n in range(20)]
    assert passed(money_gate(worlds))[:2] == [False, False]


def test_without_an_estimate_the_condition_fails() -> None:
    worlds = [world()] * 20
    for one in worlds:
        one["exploration"] = explored(0.6, through=0)
    assert passed(money_gate(worlds)) == [True, True, True, False]


def test_a_fail_is_as_plain_as_a_pass() -> None:
    worlds = [world(touched=6)] * 20
    text = "\n".join(gate_lines(Tables(worlds, "*L*", 0.95), {"G4": money_gate(worlds)}))
    assert "### G4: FAILED, 1 of 4 conditions" in text and "**FAIL**" in text and "PASS" in text
