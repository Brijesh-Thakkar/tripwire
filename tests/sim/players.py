"""Simple policies and a witness that remembers everything, for tests of the closed loop."""

from collections.abc import Callable
from typing import Any

from sim.economics import Economics, load_economics
from sim.fraud import Attempt
from sim.loop import Plan, Run, plan_world, run_world
from sim.policy import Action, KnownLabels
from sim.records import PublicPayment
from sim.world import build_world
from tests.sim.worlds import small

Rule = Callable[[PublicPayment], Action]


def approve(payment: PublicPayment) -> Action:
    return "approve"


class Simple:
    """Decides with one function and remembers what it saw."""

    def __init__(self, rule: Rule = approve, fallback: Action = "approve") -> None:
        self.rule = rule
        self.last_resort = fallback
        self.seen: list[PublicPayment] = []
        self.minutes: list[int] = []

    def new_minute(self, now_ms: int, known_labels: KnownLabels) -> None:
        self.minutes.append(now_ms)

    def decide(self, payment: PublicPayment) -> Action:
        self.seen.append(payment)
        return self.rule(payment)

    def fallback(self, payment: PublicPayment) -> Action:
        return self.last_resort


class Memory:
    def __init__(self) -> None:
        self.attempts: dict[str, Attempt] = {}
        self.final: dict[str, bool] = {}
        self.holds: list[str] = []
        self.reviews: list[str] = []
        self.lost: list[Attempt] = []
        self.minutes: list[int] = []

    def attempted(self, attempt: Attempt) -> None:
        assert attempt.payment.payment_id not in self.attempts
        self.attempts[attempt.payment.payment_id] = attempt

    def held(self, attempt: Attempt) -> None:
        self.holds.append(attempt.payment.payment_id)

    def reviewed(self, attempt: Attempt) -> None:
        self.reviews.append(attempt.payment.payment_id)

    def settled(self, attempt: Attempt, approved: bool, was_held: bool) -> None:
        assert attempt.payment.payment_id not in self.final
        self.final[attempt.payment.payment_id] = approved

    def sale_lost(self, attempt: Attempt) -> None:
        self.lost.append(attempt)

    def minute_ended(self, minute: int) -> None:
        self.minutes.append(minute)


def make_plan(changes: dict[str, Any] | None = None, cards: int = 400, days: int = 30) -> Plan:
    """Return a small world with far more fraud than normal."""
    return plan_world(
        build_world(small(cards, days, {"fraud": {"rate": 0.15}} | (changes or {})), 1)
    )


def play(
    plan: Plan, rule: Rule = approve, fallback: Action = "approve", **costs: Any
) -> tuple[Run, Simple, Memory]:
    policy, memory = Simple(rule, fallback), Memory()
    economics = Economics(**(load_economics().model_dump() | costs))
    return run_world(plan, policy, economics, memory), policy, memory
