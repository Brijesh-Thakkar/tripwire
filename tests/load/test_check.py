"""The load test must notice each thing that it exists to notice."""

import json
import re
from typing import Any

import pytest

from engine.features.payment import check_token
from tests.commands import REPO
from tests.load.check import Answer, percentile, problems_of, read, report_of
from tests.load.payments import ROUND, renamed
from tests.load.plan import Plan, Stage, load_plan

PLAN = load_plan("full")
GOOD = {"lost": 0, "changed": 0, "doubled": 0, "miscounted": 0, "peak_memory_bytes": 1}
FIXED = Stage("fixed_10", 10, 10, 0, 0, 50)
STEP = Stage("step_10", 10, 10, 0, 0, None)


def answers(stage: Stage, *statuses: int, ms: float = 5.0) -> list[Answer]:
    return [Answer(stage.name, "pay", "crd", status, "approve", ms) for status in statuses]


def problems(stage: Stage, given: list[Answer], **totals: int) -> list[str]:
    plan = Plan(PLAN.world, PLAN.limits, [stage])
    return problems_of(plan, [report_of(stage, given, PLAN.limits)], GOOD | totals)


def test_the_full_plan_is_the_one_that_the_requirement_asks_for() -> None:
    fixed = [(s.rate, s.seconds, s.p99_ms) for s in PLAN.stages if s.p99_ms]
    assert fixed == [(100, 600, 50), (200, 600, 100)]
    rates = [stage.rate for stage in PLAN.stages]
    assert rates == sorted(rates)
    assert len(rates) > 4


def test_no_payment_is_sent_by_two_stages() -> None:
    for one, following in zip(PLAN.stages, PLAN.stages[1:], strict=False):
        assert following.first > one.first + one.planned
        assert following.start > one.start + one.seconds


def test_names_are_valid_once_k6_has_filled_in_the_round() -> None:
    name = renamed("run", "crd_abcdefghij234567")
    assert (
        name == renamed("run", "crd_abcdefghij234567") != renamed("other", "crd_abcdefghij234567")
    )
    assert name.endswith(ROUND)
    check_token(name.replace(ROUND, "aaab"), "crd")
    assert '"~~~~"' in (REPO / "tests/load/decide.js").read_text(encoding="utf-8")


def test_a_clean_run_passes() -> None:
    assert problems(FIXED, answers(FIXED, *[200] * 100)) == []


@pytest.mark.parametrize("status", [0, 409, 422, 500, 503])
def test_an_error_in_a_fixed_stage_fails(status: int) -> None:
    assert problems(FIXED, answers(FIXED, *[200] * 99, status))


def test_a_payment_that_was_never_sent_fails() -> None:
    assert problems(FIXED, answers(FIXED, *[200] * 99))


@pytest.mark.parametrize("name", ["lost", "changed", "doubled", "miscounted"])
def test_a_wrong_record_fails(name: str) -> None:
    assert problems(FIXED, answers(FIXED, *[200] * 100), **{name: 1}) == [f"1 {name}"]


def test_too_much_memory_fails() -> None:
    assert problems(FIXED, answers(FIXED, *[200] * 100), peak_memory_bytes=350_000_001)


def test_a_step_may_refuse_but_not_go_wrong() -> None:
    assert problems(STEP, answers(STEP, *[200] * 50, *[503] * 50)) == []
    assert problems(STEP, answers(STEP, *[200] * 99, 500))


@pytest.mark.parametrize(
    ("given", "broke"),
    [
        (answers(STEP, *[200] * 100), False),
        (answers(STEP, *[200] * 98, 503, 503), True),
        (answers(STEP, *[200] * 98), True),
        (answers(STEP, *[200] * 100, ms=151), True),
        ([], True),
    ],
)
def test_where_a_step_breaks(given: list[Answer], broke: bool) -> None:  # noqa: FBT001
    report: dict[str, Any] = report_of(STEP, given, PLAN.limits)
    assert report["broke"] is broke
    json.dumps(report)


def test_percentiles() -> None:
    numbers = [float(n) for n in range(1, 101)]
    assert [percentile(numbers, share) for share in (0.5, 0.95, 0.99)] == [50, 95, 99]
    assert percentile([3.0], 0.99) == 3
    assert percentile([], 0.99) == 0


def test_reading_what_k6_wrote() -> None:
    assert read(
        ["fixed_100,pay_a,crd_b,200,block,4.21\n", "fixed_100,pay_c,crd_b,0,,2000.00\n"]
    ) == [
        Answer("fixed_100", "pay_a", "crd_b", 200, "block", 4.21),
        Answer("fixed_100", "pay_c", "crd_b", 0, "", 2000.0),
    ]
    script = (REPO / "tests/load/decide.js").read_text(encoding="utf-8")
    fields = re.search(r"console\.log\(\[(.+?)\]", script)
    assert fields
    assert fields[1] == "stage, payment_id, card_id, answer.status, action, took"


def test_the_whole_test_fits_in_the_memory_of_valkey() -> None:
    conf = (REPO / "config/valkey/valkey.conf").read_text(encoding="utf-8")
    most = re.search(r"^maxmemory (\d+)mb$", conf, re.MULTILINE)
    assert most
    assert sum(stage.planned for stage in PLAN.stages) * 1_340 < int(most[1]) * 2**20 * 0.9
