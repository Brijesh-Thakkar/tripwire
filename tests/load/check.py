"""Says what a load test found: python -m tests.load.check --profile short

Compares each answer that k6 got with the record in Postgres and the windows in Valkey. Fails if a
decision was lost, changed, made twice or counted wrongly, if a payment in a fixed stage got no
decision or was never sent, or if the API used too much memory. A missed speed target is
reported, and does not fail the run. Writes /load/report.json.
"""

import argparse
import json
import re
import sys
from collections import Counter, defaultdict
from collections.abc import Iterable
from pathlib import Path
from typing import Any, NamedTuple

import httpx

from tests.integration.ledger import check
from tests.integration.stack import HEADERS, URL, valkey
from tests.load.plan import Limits, Plan, Stage, load_plan

FOLDER = Path("/load")
TOGETHER = 5_000


class Answer(NamedTuple):
    stage: str
    payment_id: str
    card_id: str
    status: int  # 0 if there was no answer at all
    action: str
    ms: float


def read(lines: Iterable[str]) -> list[Answer]:
    parts = (line.strip().split(",") for line in lines if line.strip())
    return [
        Answer(stage, payment, card, int(status), action, float(ms))
        for stage, payment, card, status, action, ms in parts
    ]


def percentile(ordered: list[float], share: float) -> float:
    """Return the smallest value that at least this share does not pass."""
    return ordered[max(0, -int(-len(ordered) * share // 1) - 1)] if ordered else 0.0


def report_of(stage: Stage, answers: list[Answer], limits: Limits) -> dict[str, Any]:
    """Times are those of the payments that got a decision."""
    times = sorted(one.ms for one in answers if one.status == 200)
    failed = sum(one.status != 200 for one in answers)
    p99 = percentile(times, 0.99)
    never_sent = max(0, stage.planned - len(answers))
    broke = (failed + never_sent) > limits.late_share * stage.planned or p99 > limits.late_ms
    return {
        "stage": stage.name,
        "rate": stage.rate,
        "seconds": stage.seconds,
        "answers": {str(status): n for status, n in Counter(a.status for a in answers).items()},
        "never_sent": never_sent,
        "p50_ms": percentile(times, 0.5),
        "p95_ms": percentile(times, 0.95),
        "p99_ms": p99,
        "max_ms": times[-1] if times else 0.0,
        "target_p99_ms": stage.p99_ms,
        "target_met": None if stage.p99_ms is None else bool(times) and p99 <= stage.p99_ms,
        "broke": broke or not times,
    }


def problems_of(plan: Plan, stages: list[dict[str, Any]], totals: dict[str, int]) -> list[str]:
    """Return why the run fails. Nothing means that it passes."""
    found = [f"{totals[name]} {name}" for name in ("lost", "changed", "doubled", "miscounted")
             if totals[name]]  # fmt: skip
    for stage in stages:
        errors = {status: n for status, n in stage["answers"].items() if status != "200"}
        if stage["target_p99_ms"] is not None and (errors or stage["never_sent"]):
            found.append(f"{stage['stage']}: errors {errors}, never sent {stage['never_sent']}")
        if unexpected := set(errors) - {"0", "503"}:
            found.append(f"{stage['stage']}: answers {sorted(unexpected)}")
    if totals["peak_memory_bytes"] > plan.limits.memory_bytes:
        found.append(f"the API used {totals['peak_memory_bytes']} bytes")
    return found


def on_record(answers: list[Answer]) -> tuple[dict[str, int], dict[str, int]]:
    """Compare the decisions that callers got with those in Postgres, and count the fallbacks."""
    told = {one.payment_id: one.action for one in answers if one.status == 200}
    names = list(told)
    totals: Counter[str] = Counter(lost=0, changed=0, doubled=0)
    fallbacks: Counter[str] = Counter()
    for begin in range(0, len(names), TOGETHER):
        verdict = check({name: told[name] for name in names[begin : begin + TOGETHER]}, 120)
        totals.update(lost=verdict.lost, changed=verdict.changed, doubled=verdict.doubled)
        fallbacks.update(verdict.fallbacks)
    return dict(totals), dict(fallbacks)


def miscounted(answers: list[Answer]) -> int:
    """Return how many cards have a window without each decided payment, or with one twice.

    A payment that got no decision may be in the window or not: the caller cannot know.
    """
    sent: defaultdict[str, list[bool]] = defaultdict(list)
    for one in answers:
        sent[one.card_id].append(one.status == 200)
    cards = list(sent)
    wrong = 0
    with valkey() as client:
        for begin in range(0, len(cards), TOGETHER):
            part = cards[begin : begin + TOGETHER]
            pipe = client.pipeline(transaction=False)
            for card in part:
                pipe.llen(f"tw:live:events:{card}")
            for card, count in zip(part, pipe.execute(), strict=True):
                wrong += not sum(sent[card]) <= count <= len(sent[card])
    return wrong


def gauge(name: str) -> int:
    text = httpx.get(f"{URL}/metrics", headers=HEADERS, timeout=5).text
    found = re.search(rf"^tripwire_{name} (\d+)$", text, re.MULTILINE)
    assert found, f"no {name} in the metrics"
    return int(found[1])


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--profile", choices=["short", "full"], required=True)
    parser.add_argument("--where", required=True, help="what the numbers were measured on")
    given = parser.parse_args()
    plan = load_plan(given.profile)
    with (FOLDER / "answers.csv").open(encoding="utf-8") as file:
        answers = read(file)
    by_stage: defaultdict[str, list[Answer]] = defaultdict(list)
    for one in answers:
        by_stage[one.stage].append(one)
    stages = [report_of(stage, by_stage[stage.name], plan.limits) for stage in plan.stages]
    record, fallbacks = on_record(answers)
    totals = {"decided": sum(one.status == 200 for one in answers)} | record
    totals["miscounted"] = miscounted(answers)
    totals["peak_memory_bytes"] = gauge("peak_memory_bytes")
    problems = problems_of(plan, stages, totals)
    broke = next((one["rate"] for one in stages if one["broke"]), None)
    report = {
        "where": given.where,
        "profile": given.profile,
        "stages": stages,
        "first_rate_that_broke": broke,
        "totals": totals,
        "fallbacks": fallbacks,
        "problems": problems,
    }
    (FOLDER / "report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(table(report))
    return 1 if problems else 0


def table(report: dict[str, Any]) -> str:
    lines = [f"Measured on: {report['where']}", "",
             "| Stage | p50 ms | p95 ms | p99 ms | Max ms | Answers | Never sent | Target p99 |",
             "| --- | --- | --- | --- | --- | --- | --- | --- |"]  # fmt: skip
    for one in report["stages"]:
        met = {None: "none", True: "met", False: "MISSED"}[one["target_met"]]
        target = f"{one['target_p99_ms']} ms, {met}" if one["target_met"] is not None else met
        answers = ", ".join(f"{status}: {n}" for status, n in sorted(one["answers"].items()))
        lines.append(
            f"| {one['rate']}/s for {one['seconds']} s | {one['p50_ms']:.1f} | "
            f"{one['p95_ms']:.1f} | {one['p99_ms']:.1f} | {one['max_ms']:.1f} | {answers} | "
            f"{one['never_sent']} | {target} |"
        )
    broke = report["first_rate_that_broke"]
    lines += ["", f"First rate that broke: {f'{broke}/s' if broke else 'none in this test'}",
              f"Totals: {json.dumps(report['totals'])}",
              f"Decisions with a fallback: {json.dumps(report['fallbacks'])}",
              f"Result: {'FAILED: ' + '; '.join(report['problems']) if report['problems'] else 'passed'}"]  # fmt: skip # noqa: E501
    return "\n".join(lines)


if __name__ == "__main__":
    sys.exit(main())
